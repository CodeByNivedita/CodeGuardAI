"""Static example only. Nothing in the example is imported or executed."""
import json
from codeguard.modules.method_plan import Index

FILES = {
    'shop/__init__.py': '',
    'shop/mathops.py': 'def subtract(amount, discount):\n    return amount + discount\n',
    'shop/order.py': '''from .mathops import subtract as adjust

class Order:
    def total(self, amount):
        return self.net(amount, 15)

    def net(self, amount, discount):
        return adjust(amount, discount)
''',
    'tests/test_order.py': '''from shop.order import Order as Cart

class TestOrder:
    def test_discount(self):
        order = Cart()
        actual = order.total(100)
        assert actual == 85

    def test_zero(self):
        assert Cart().net(50, 0) == 50
''',
}
TEST = 'tests/test_order.py::TestOrder::test_discount'


def main():
    plan = Index(FILES).report(TEST)['plan']
    print('STATIC EXAMPLE | reported failure only | LIVE PUBLICATION BLOCKED')
    print(json.dumps(plan, indent=2))
    return int(plan['status'] != 'REVIEW' or [x['depth'] for x in plan['candidates']] != [0, 1, 2])


if __name__ == '__main__':
    raise SystemExit(main())
