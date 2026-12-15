"""
Tests for shop sections (category-tree based) and the staff-only bulk
product/category endpoints.
"""
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from customer_data.models import Order, OrderItem
from warranty.models import WarrantyRule
from .models import Product, ProductCategory, SolarPackage, SolarPackageProduct
from .sections import build_category_section_map, section_for_slug

User = get_user_model()

# The Product post_save signal talks to Meta; keep every test offline.
META = patch('meta_integration.catalog_service.MetaCatalogService')


def make_product(name, category=None, **kw):
    return Product.objects.create(
        name=name, product_type='hardware', category=category,
        price=Decimal('100.00'), is_active=True, published=True, **kw,
    )


class SectionMappingTests(TestCase):
    def test_prefix_tolerant_slug_matching(self):
        self.assertEqual(section_for_slug('phones'), 'phones')
        self.assertEqual(section_for_slug('phones-tablets'), 'phones')
        self.assertEqual(section_for_slug('appliances'), 'appliances')
        self.assertIsNone(section_for_slug('phonesaccessories'))  # needs a word boundary
        self.assertIsNone(section_for_slug('inverters'))

    def test_section_resolves_through_category_ancestry(self):
        appliances = ProductCategory.objects.create(name='Appliances')
        fridges = ProductCategory.objects.create(name='Fridges', parent=appliances)
        chest = ProductCategory.objects.create(name='Chest Freezers', parent=fridges)
        loose = ProductCategory.objects.create(name='Inverters')

        m = build_category_section_map()
        self.assertEqual(m[appliances.pk], 'appliances')
        self.assertEqual(m[fridges.pk], 'appliances')
        self.assertEqual(m[chest.pk], 'appliances')
        self.assertIsNone(m[loose.pk])

    def test_cycle_in_category_tree_does_not_hang(self):
        a = ProductCategory.objects.create(name='A')
        b = ProductCategory.objects.create(name='B', parent=a)
        ProductCategory.objects.filter(pk=a.pk).update(parent=b)
        m = build_category_section_map()
        self.assertIsNone(m[a.pk])
        self.assertIsNone(m[b.pk])


@META
class SectionApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        phones = ProductCategory.objects.create(name='Phones & Tablets')
        smart = ProductCategory.objects.create(name='Smartphones', parent=phones)
        solar = ProductCategory.objects.create(name='Solar')
        self.phone = make_product('Galaxy A15', smart)
        self.headphones = make_product('Wireless Headphones', None)
        self.panel = make_product('450W Panel', solar)

    def test_products_carry_their_section(self, _meta):
        res = self.client.get('/crm-api/products/products/')
        self.assertEqual(res.status_code, 200)
        by_name = {p['name']: p for p in res.data['results']}
        self.assertEqual(by_name['Galaxy A15']['section'], 'phones')
        self.assertEqual(by_name['Galaxy A15']['category']['section'], 'phones')
        self.assertEqual(by_name['450W Panel']['section'], 'solar')
        self.assertIsNone(by_name['Wireless Headphones']['section'])

    def test_section_filter(self, _meta):
        res = self.client.get('/crm-api/products/products/?section=phones')
        self.assertEqual([p['name'] for p in res.data['results']], ['Galaxy A15'])
        res = self.client.get('/crm-api/products/products/?section=phones,solar')
        self.assertEqual({p['name'] for p in res.data['results']}, {'Galaxy A15', '450W Panel'})

    def test_list_query_count_does_not_grow_with_products(self, _meta):
        self.client.get('/crm-api/products/products/')  # warm up content types etc.
        with CaptureQueriesContext(connection) as ctx:
            self.client.get('/crm-api/products/products/')
        baseline = len(ctx.captured_queries)
        cat = ProductCategory.objects.get(name='Smartphones')
        for i in range(10):
            make_product(f'Phone {i}', cat)
        with self.assertNumQueries(baseline):
            self.client.get('/crm-api/products/products/')

    def test_sections_endpoint(self, _meta):
        res = self.client.get('/crm-api/products/categories/sections/')
        self.assertEqual(res.status_code, 200)
        by_key = {s['key']: s for s in res.data}
        self.assertEqual(by_key['phones']['category_name'], 'Phones & Tablets')
        self.assertIsNone(by_key['appliances']['category_id'])


class SeedSectionsCommandTests(TestCase):
    def test_creates_missing_and_is_idempotent(self):
        ProductCategory.objects.create(name='solar', description='existing')
        call_command('seed_shop_sections', stdout=StringIO())
        call_command('seed_shop_sections', stdout=StringIO())
        roots = set(ProductCategory.objects.filter(parent__isnull=True).values_list('name', flat=True))
        self.assertEqual(roots, {'solar', 'Appliances', 'Phones', 'Starlink', 'Tech', 'Furniture'})
        self.assertEqual(ProductCategory.objects.get(name='solar').description, 'existing')
        self.assertEqual(ProductCategory.objects.get(name='Appliances').google_product_category,
                         'Home & Garden > Household Appliances')

    def test_dry_run_writes_nothing(self):
        call_command('seed_shop_sections', '--dry-run', stdout=StringIO())
        self.assertFalse(ProductCategory.objects.exists())

    def test_admin_endpoint_creates_missing_staff_only(self):
        c = APIClient()
        url = '/crm-api/products/categories/sections/create-missing/'
        c.force_authenticate(User.objects.create_user('client', password='x'))
        self.assertEqual(c.post(url).status_code, 403)
        c.force_authenticate(User.objects.create_user('admin', password='x', is_staff=True))
        res = c.post(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual({r['status'] for r in res.data}, {'created'})
        self.assertEqual({r['status'] for r in c.post(url).data}, {'exists'})

    def test_nested_namesake_is_not_moved(self):
        parent = ProductCategory.objects.create(name='Electronics')
        ProductCategory.objects.create(name='Phones', parent=parent)
        out = StringIO()
        call_command('seed_shop_sections', stdout=out)
        self.assertIn('nested', out.getvalue())
        self.assertEqual(ProductCategory.objects.get(name='Phones').parent, parent)


@META
class BulkProductDeleteTests(TestCase):
    URL = '/crm-api/products/products/bulk-delete/'

    def setUp(self):
        self.staff = User.objects.create_user('admin', password='x', is_staff=True)
        self.client = APIClient()
        self.client.force_authenticate(self.staff)
        self.free = make_product('Unused Fridge')
        self.sold = make_product('Sold Phone', whatsapp_catalog_id='meta-1')
        order = Order.objects.create(name='Order 1')
        OrderItem.objects.create(order=order, product=self.sold, quantity=1, unit_price=Decimal('100'))

    def test_requires_staff(self, _meta):
        for user in (None, User.objects.create_user('client', password='x')):
            c = APIClient()
            if user:
                c.force_authenticate(user)
            res = c.post(self.URL, {'ids': [self.free.pk]}, format='json')
            self.assertIn(res.status_code, (401, 403))
        self.assertTrue(Product.objects.filter(pk=self.free.pk).exists())

    def test_single_item_writes_are_staff_only_too(self, _meta):
        c = APIClient()
        c.force_authenticate(User.objects.create_user('client', password='x'))
        res = c.delete(f'/crm-api/products/products/{self.free.pk}/')
        self.assertEqual(res.status_code, 403)
        self.assertTrue(Product.objects.filter(pk=self.free.pk).exists())

    def test_deletes_free_and_archives_sold(self, _meta):
        with patch('products_and_services.views.hide_products_in_meta_catalog.delay') as hide, \
                self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(self.URL, {'ids': [self.free.pk, self.sold.pk, 999999]}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['deleted'], [self.free.pk])
        self.assertEqual([a['id'] for a in res.data['archived']], [self.sold.pk])
        self.assertIn('order item', res.data['archived'][0]['reason'])
        self.assertEqual(res.data['not_found'], [999999])

        self.assertFalse(Product.objects.filter(pk=self.free.pk).exists())
        self.sold.refresh_from_db()
        self.assertFalse(self.sold.is_active)
        self.assertFalse(self.sold.published)
        self.assertEqual(OrderItem.objects.filter(product=self.sold).count(), 1)  # history intact
        hide.assert_called_once_with([self.sold.pk])

    def test_archive_off_reports_blocked(self, _meta):
        res = self.client.post(self.URL, {'ids': [self.sold.pk], 'archive_protected': False}, format='json')
        self.assertEqual([b['id'] for b in res.data['blocked']], [self.sold.pk])
        self.sold.refresh_from_db()
        self.assertTrue(self.sold.is_active)

    def test_dry_run_changes_nothing_and_reports_side_effects(self, _meta):
        pkg = SolarPackage.objects.create(name='3kW Starter', system_size=Decimal('3'), price=Decimal('1000'))
        SolarPackageProduct.objects.create(solar_package=pkg, product=self.free)
        WarrantyRule.objects.create(name='Fridge 1y', product=self.free, warranty_duration_days=365)

        with patch('products_and_services.views.hide_products_in_meta_catalog.delay') as hide, \
                self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(self.URL, {'ids': [self.free.pk, self.sold.pk], 'dry_run': True}, format='json')
        self.assertTrue(res.data['dry_run'])
        self.assertEqual(res.data['deleted'], [self.free.pk])
        self.assertEqual(res.data['side_effects']['removed_from_solar_packages'], ['3kW Starter'])
        self.assertEqual(res.data['side_effects']['warranty_rules_deleted'], 1)

        self.assertTrue(Product.objects.filter(pk=self.free.pk).exists())
        self.sold.refresh_from_db()
        self.assertTrue(self.sold.is_active)
        self.assertEqual(SolarPackageProduct.objects.count(), 1)
        hide.assert_not_called()

    def test_meta_deletion_is_queued_after_commit(self, _meta):
        synced = make_product('Synced TV', whatsapp_catalog_id='meta-2')
        with patch('products_and_services.tasks.delete_meta_catalog_entries.delay') as delete_task, \
                self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.URL, {'ids': [synced.pk]}, format='json')
        delete_task.assert_called_once_with([{'catalog_id': 'meta-2', 'name': 'Synced TV'}])

    def test_validation(self, _meta):
        for body in ({}, {'ids': []}, {'ids': 'x'}, {'ids': ['a']}, {'ids': [True]}, {'ids': list(range(501))}):
            res = self.client.post(self.URL, body, format='json')
            self.assertEqual(res.status_code, 400, body)


@META
class BulkProductUpdateTests(TestCase):
    URL = '/crm-api/products/products/bulk-update/'

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_user('admin', password='x', is_staff=True))
        self.cat = ProductCategory.objects.create(name='Appliances')
        self.a = make_product('Fridge')
        self.b = make_product('Stove')

    def test_move_to_category_and_unpublish(self, _meta):
        res = self.client.post(self.URL, {
            'ids': [self.a.pk, self.b.pk],
            'changes': {'category_id': self.cat.pk, 'published': False},
        }, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['updated'], 2)
        for p in (self.a, self.b):
            p.refresh_from_db()
            self.assertEqual(p.category, self.cat)
            self.assertFalse(p.published)

    def test_rejects_unknown_fields_and_bad_values(self, _meta):
        bad = [
            {'price': 1},
            {'is_active': False},
            {'category_id': 999999},
            {'category_id': 'abc'},
            {'published': 'yes'},
        ]
        for changes in bad:
            res = self.client.post(self.URL, {'ids': [self.a.pk], 'changes': changes}, format='json')
            self.assertEqual(res.status_code, 400, changes)


class BulkCategoryDeleteTests(TestCase):
    URL = '/crm-api/products/categories/bulk-delete/'

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_user('admin', password='x', is_staff=True))

    @META
    def test_products_survive_uncategorised(self, _meta):
        root = ProductCategory.objects.create(name='Appliances')
        child = ProductCategory.objects.create(name='Fridges', parent=root)
        product = make_product('Fridge', root)
        WarrantyRule.objects.create(name='Appl 1y', product_category=root, warranty_duration_days=365)

        preview = self.client.post(self.URL, {'ids': [root.pk], 'dry_run': True}, format='json')
        self.assertEqual(preview.data['side_effects'], {
            'products_uncategorised': 1,
            'subcategories_moved_to_top_level': 1,
            'warranty_rules_deleted': 1,
            'shop_sections_removed': ['appliances'],
        })
        self.assertTrue(ProductCategory.objects.filter(pk=root.pk).exists())

        res = self.client.post(self.URL, {'ids': [root.pk]}, format='json')
        self.assertEqual(res.data['deleted'], [root.pk])
        product.refresh_from_db()
        child.refresh_from_db()
        self.assertIsNone(product.category)
        self.assertIsNone(child.parent)

    def test_requires_staff(self):
        cat = ProductCategory.objects.create(name='X')
        c = APIClient()
        c.force_authenticate(User.objects.create_user('client', password='x'))
        self.assertEqual(c.post(self.URL, {'ids': [cat.pk]}, format='json').status_code, 403)
        self.assertEqual(c.delete(f'/crm-api/products/categories/{cat.pk}/').status_code, 403)
