"""Tests for WhatsApp Business Profile management endpoints."""
from io import BytesIO
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from .models import MetaAppConfig

User = get_user_model()
URL = '/crm-api/meta/api/business-profile/'
PHOTO_URL = '/crm-api/meta/api/business-profile/photo/'

PROFILE = {
    'about': 'Solar, appliances & phones',
    'address': 'Harare',
    'description': 'Pfungwa',
    'email': 'info@example.com',
    'profile_picture_url': 'https://cdn.example/p.jpg',
    'websites': ['https://hanna.co.zw/'],
    'vertical': 'RETAIL',
}


def meta_response(json_body, ok=True, status_code=200):
    r = MagicMock()
    r.ok = ok
    r.status_code = status_code
    r.json.return_value = json_body
    return r


def image_file(size=(640, 640), fmt='JPEG', name='p.jpg'):
    buf = BytesIO()
    Image.new('RGB', size, 'orange').save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


class BusinessProfileTests(TestCase):
    def setUp(self):
        identity = patch('meta_integration.business_profile.requests.get',
                         return_value=meta_response({'verified_name': 'Pfungwa Solar',
                                                     'display_phone_number': '+263 77 000 0000'}))
        self.identity = identity.start()
        self.addCleanup(identity.stop)
        MetaAppConfig.objects.create(
            name='Primary', verify_token='v', access_token='SECRET-TOKEN', phone_number_id='PNID',
            waba_id='W', api_version='v19.0', is_active=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_user('admin', password='x', is_staff=True))

    def test_staff_only(self):
        c = APIClient()
        self.assertIn(c.get(URL).status_code, (401, 403))
        c.force_authenticate(User.objects.create_user('client', password='x'))
        self.assertEqual(c.get(URL).status_code, 403)
        self.assertEqual(c.patch(URL, {'about': 'x'}, format='json').status_code, 403)
        self.assertEqual(c.post(PHOTO_URL, {}).status_code, 403)

    @patch('meta_integration.business_profile.requests.request')
    def test_get_profile(self, req):
        req.return_value = meta_response({'data': [PROFILE]})
        res = self.client.get(URL)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['profile'], PROFILE)
        self.assertIn({'value': 'RETAIL', 'label': 'Shopping and Retail'}, res.data['verticals'])
        self.assertEqual(res.data['verified_name'], 'Pfungwa Solar')
        method, url = req.call_args.args
        self.assertEqual((method, url), ('GET', 'https://graph.facebook.com/v19.0/PNID/whatsapp_business_profile'))

    @patch('meta_integration.business_profile.requests.request')
    def test_update_sends_only_cleaned_fields(self, req):
        req.side_effect = [meta_response({'success': True}), meta_response({'data': [PROFILE]})]
        res = self.client.patch(URL, {'about': '  New about  ', 'websites': ['https://a.co', ''],
                                      'vertical': 'RETAIL'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        sent = req.call_args_list[0].kwargs['json']
        self.assertEqual(sent, {'messaging_product': 'whatsapp', 'about': 'New about',
                                'websites': ['https://a.co'], 'vertical': 'RETAIL'})

    @patch('meta_integration.business_profile.requests.request')
    def test_validation_errors_never_reach_meta(self, req):
        cases = [
            ({'about': 'x' * 140}, 'about'),
            ({'about': ''}, 'about'),
            ({'email': 'not-an-email'}, 'email'),
            ({'websites': ['hanna.co.zw']}, 'websites'),
            ({'websites': ['https://a.co', 'https://b.co', 'https://c.co']}, 'websites'),
            ({'vertical': 'CASINO'}, 'vertical'),
        ]
        for body, field in cases:
            res = self.client.patch(URL, body, format='json')
            self.assertEqual(res.status_code, 400, body)
            self.assertIn(field, res.data['field_errors'], body)
        self.assertEqual(self.client.patch(URL, {'display_name': 'X'}, format='json').status_code, 400)
        req.assert_not_called()

    @patch('meta_integration.business_profile.requests.request')
    def test_meta_error_is_reported_without_leaking_the_token(self, req):
        req.return_value = meta_response(
            {'error': {'message': 'Invalid parameter', 'code': 100}}, ok=False, status_code=400)
        res = self.client.get(URL)
        self.assertEqual(res.status_code, 502)
        self.assertIn('Invalid parameter', res.data['error'])
        self.assertNotIn('SECRET-TOKEN', str(res.data))

    @patch('meta_integration.business_profile.requests.request')
    def test_identity_lookup_failure_is_not_fatal(self, req):
        req.return_value = meta_response({'data': [PROFILE]})
        self.identity.return_value = meta_response({}, ok=False, status_code=400)
        res = self.client.get(URL)
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(res.data['verified_name'])

    def test_no_active_config(self):
        MetaAppConfig.objects.update(is_active=False)
        self.assertEqual(self.client.get(URL).status_code, 400)

    @override_settings(META_APP_ID='APP123')
    @patch('meta_integration.business_profile.requests.request')
    def test_photo_upload_flow(self, req):
        req.side_effect = [
            meta_response({'id': 'upload:SESSION'}),
            meta_response({'h': 'HANDLE'}),
            meta_response({'success': True}),
            meta_response({'data': [PROFILE]}),
        ]
        res = self.client.post(PHOTO_URL, {'photo': image_file()}, format='multipart')
        self.assertEqual(res.status_code, 200, res.data)
        calls = req.call_args_list
        self.assertTrue(calls[0].args[1].endswith('/APP123/uploads'))
        self.assertEqual(calls[0].kwargs['params']['file_type'], 'image/jpeg')
        self.assertTrue(calls[1].args[1].endswith('/upload:SESSION'))
        self.assertEqual(calls[1].kwargs['headers']['file_offset'], '0')
        self.assertEqual(calls[2].kwargs['json'], {'messaging_product': 'whatsapp', 'profile_picture_handle': 'HANDLE'})

    @patch('meta_integration.business_profile.requests.request')
    def test_photo_rejected_before_any_upload(self, req):
        too_small = image_file(size=(100, 100))
        not_image = SimpleUploadedFile('x.jpg', b'GIF89a fake', content_type='image/jpeg')
        for f in (too_small, not_image):
            res = self.client.post(PHOTO_URL, {'photo': f}, format='multipart')
            self.assertEqual(res.status_code, 400)
        self.assertEqual(self.client.post(PHOTO_URL, {}, format='multipart').status_code, 400)
        req.assert_not_called()
