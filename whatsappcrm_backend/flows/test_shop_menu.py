"""Tests for the WhatsApp bot's shop departments (Appliances, Phones, ...)."""
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings

from conversations.models import Contact
from flows.actions import MPM_MAX_ITEMS, build_section_product_list_payload, send_section_products
from flows.definitions.main_menu_flow import MAIN_MENU_FLOW
from meta_integration.models import MetaAppConfig
from products_and_services.models import Product, ProductCategory

# Product post_save syncs to Meta; keep these tests offline.
META = patch('meta_integration.catalog_service.MetaCatalogService')


class MenuDefinitionTests(TestCase):
    """WhatsApp rejects list messages that break these limits, so the whole menu would fail."""

    def test_list_messages_respect_whatsapp_limits(self):
        steps = {s['name']: s for s in MAIN_MENU_FLOW['steps']}
        for step in MAIN_MENU_FLOW['steps']:
            for t in step.get('transitions', []):
                self.assertIn(t['to_step'], steps, f"{step['name']} -> missing step {t['to_step']}")
            interactive = step.get('config', {}).get('message_config', {}).get('interactive', {})
            if interactive.get('type') != 'list':
                continue
            rows = [r for sec in interactive['action']['sections'] for r in sec['rows']]
            self.assertLessEqual(len(rows), 10, step['name'])
            self.assertLessEqual(len(interactive['action']['button']), 20, step['name'])
            for r in rows:
                self.assertLessEqual(len(r['title']), 24, r['title'])
                self.assertLessEqual(len(r.get('description', '')), 72, r['description'])
            self.assertEqual(len({r['id'] for r in rows}), len(rows), f"duplicate row ids in {step['name']}")

    def test_every_department_is_reachable(self):
        steps = {s['name']: s for s in MAIN_MENU_FLOW['steps']}
        submenu = steps['show_shop_submenu']
        targets = {t['condition_config']['value']: t['to_step'] for t in submenu['transitions']}
        for key in ('solar', 'appliances', 'phones', 'starlink', 'furniture', 'tech'):
            step = steps[targets[f'shop_{key}']]
            action = step['config']['actions_to_run'][0]
            self.assertEqual(action['action_type'], 'send_section_products')
            self.assertEqual(action['params_template'], {'section': key})


@META
@override_settings(SHOP_PUBLIC_URL='https://shop.example/shop')
class SendSectionProductsTests(TestCase):
    def setUp(self):
        self.config = MetaAppConfig.objects.create(
            name='Test', verify_token='t', access_token='a', phone_number_id='123',
            waba_id='456', catalog_id='CAT1', is_active=True,
        )
        self.contact = Contact.objects.create(whatsapp_id='263770000000', name='Tester')
        self.appliances = ProductCategory.objects.create(name='Appliances')
        self.fridges = ProductCategory.objects.create(name='Fridges', parent=self.appliances)
        self.stoves = ProductCategory.objects.create(name='Stoves', parent=self.appliances)

    def make(self, name, category, sku, synced=True, stock=5, **kw):
        fields = dict(name=name, product_type='hardware', category=category, sku=sku,
                      price=Decimal('300'), is_active=True, published=True, stock_quantity=stock)
        fields.update(kw)
        p = Product.objects.create(**fields)
        Product.objects.filter(pk=p.pk).update(whatsapp_catalog_id=f'meta-{sku}' if synced else None)
        return p

    def test_product_list_grouped_by_subcategory_and_only_synced(self, _meta):
        self.make('Defy 300L Fridge', self.fridges, 'FR-1')
        self.make('Hisense Chest Freezer', self.fridges, 'FR-2', stock=0)
        self.make('4 Plate Stove', self.stoves, 'ST-1')
        self.make('Not In Meta', self.stoves, 'ST-2', synced=False)
        self.make('Hidden', self.stoves, 'ST-3', published=False)

        actions = send_section_products(self.contact, {}, {'section': 'appliances'})
        self.assertEqual(len(actions), 1)
        data = actions[0]['data']
        self.assertEqual(actions[0]['message_type'], 'interactive')
        self.assertEqual(data['type'], 'product_list')
        self.assertEqual(data['action']['catalog_id'], 'CAT1')
        sections = {s['title']: [i['product_retailer_id'] for i in s['product_items']] for s in data['action']['sections']}
        self.assertEqual(sections, {'Fridges': ['FR-1', 'FR-2'], 'Stoves': ['ST-1']})

    def test_caps_at_30_items_and_links_to_the_rest(self, _meta):
        for i in range(MPM_MAX_ITEMS + 5):
            self.make(f'Fridge {i:02d}', self.fridges, f'F{i:02d}')
        data = build_section_product_list_payload('appliances', 'CAT1')
        items = [i for s in data['action']['sections'] for i in s['product_items']]
        self.assertEqual(len(items), MPM_MAX_ITEMS)
        self.assertIn('https://shop.example/shop/appliances', data['body']['text'])

    def test_in_stock_items_win_the_slots(self, _meta):
        for i in range(MPM_MAX_ITEMS):
            self.make(f'A Out {i:02d}', self.fridges, f'O{i:02d}', stock=0)
        self.make('Z In Stock', self.fridges, 'IN-1', stock=3)
        data = build_section_product_list_payload('appliances', 'CAT1')
        skus = [i['product_retailer_id'] for s in data['action']['sections'] for i in s['product_items']]
        self.assertEqual(skus[0], 'IN-1')

    def test_falls_back_to_website_link_when_nothing_synced(self, _meta):
        self.make('Phone not synced', None, 'PH-1', synced=False)
        actions = send_section_products(self.contact, {}, {'section': 'phones'})
        self.assertEqual(actions[0]['message_type'], 'text')
        self.assertIn('https://shop.example/shop/phones', actions[0]['data']['body'])

    def test_falls_back_without_catalog_id(self, _meta):
        self.make('Defy 300L Fridge', self.fridges, 'FR-1')
        MetaAppConfig.objects.filter(pk=self.config.pk).update(catalog_id=None)
        actions = send_section_products(self.contact, {}, {'section': 'appliances'})
        self.assertEqual(actions[0]['message_type'], 'text')

    def test_unknown_section_sends_nothing(self, _meta):
        self.assertEqual(send_section_products(self.contact, {}, {'section': 'boats'}), [])
