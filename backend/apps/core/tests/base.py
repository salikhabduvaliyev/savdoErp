"""Testlar uchun umumiy importlar, sana va Base (kompaniya, foydalanuvchi, ma'lumotnomalar)."""
from datetime import timedelta
from decimal import Decimal as D
from unittest import skipUnless

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.sample_roles import create_sample_roles
from apps.accounts.services import register_company
from apps.core.models import Branch, Company, ExchangeRate, Plan
from apps.core.money import MoneyBag, convert
from apps.core.tenancy import set_context, tenant_context
from apps.crm.models import Counterparty
from apps.finance.models import Account, ExpenseCategory, Transaction
from apps.hr.models import KpiResult, KpiScale, KpiTemplate
from apps.orders.models import Estimate, EstimateMaterial, EstimateService, Order
from apps.orders.services import order_costing
from apps.production.models import Department, Operation, ProductionTask
from apps.sales import services as sales
from apps.sales.models import Sale, SaleItem
from apps.warehouse.models import Material, StockMove, Warehouse
from apps.warehouse.services import post_move, reserve_for_order

T = timezone.localdate()


class Base(TestCase):
    def setUp(self):
        self.company, self.owner = register_company(company_name="Test MChJ", full_name="Ega", phone="1",
                                                    username="owner", password="Parol12345!")
        self._ctx = tenant_context(self.company)
        self._ctx.__enter__()
        ExchangeRate.objects.create(date=T - timedelta(days=30), usd_uzs=12500)
        self.client_obj = Counterparty.objects.create(name="Mijoz B")
        self.wh = Warehouse.objects.get(name="Asosiy ombor")
        self.profil = Material.objects.create(name="Profil", unit="pcs", currency="USD", min_qty=100)
        self.oyna = Material.objects.create(name="Oyna", unit="m2", currency="UZS", min_qty=60)
        self.dep = Department.objects.create(name="Kesish", sequence=10)
        self.op_cut = Operation.objects.create(name="Oyna kesish", department=self.dep, unit="m2", default_rate=35000, rate_currency="UZS")
        self.op_mount = Operation.objects.create(name="Montaj", department=self.dep, unit="pcs", default_rate=120, rate_currency="USD")
        self.order = Order.objects.create(client=self.client_obj, currency="USD", amount=4200, plan_date=T + timedelta(days=5),
                                          date=T - timedelta(days=1))

    def tearDown(self):
        self._ctx.__exit__(None, None, None)
        set_context(None, None)


def r_time(text):
    from datetime import time

    return time.fromisoformat(text)
