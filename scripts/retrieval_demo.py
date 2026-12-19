"""Run with python -m scripts.retrieval_demo from the checkout."""
from pathlib import Path
from tempfile import TemporaryDirectory

from codeguard.modules.retrieval import retrieve, validate
from codeguard.modules.smart_terminal import answer
from codeguard.security.inventory import identity


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        source = root / 'fees.py'
        source.write_text('def fee(x):\n    return x + 1\n')
        (root / 'cart.py').write_text('from fees import fee as cost\ndef total(x):\n    return cost(x)\n')
        (root / 'test_cart.py').write_text('import cart\ndef test_total():\n    assert cart.total(2) == 3\n')
        expected = identity(root)
        for question in ('definition: fee', 'kaun call karta hai: fee', 'संबंधित टेस्ट: fee'):
            result = answer(question, root, expected)
            if result.status != 'SUCCESS':
                raise RuntimeError(result.reason)
            print(result.stdout)
        old = retrieve(root, expected, 'fee', 'tests')
        source.write_text('def fee(x):\n    return x + 2\n')
        try:
            validate(root, expected, old)
        except ValueError:
            print('STALE EVIDENCE REJECTED')
        else:
            raise AssertionError('Stale citation accepted')


if __name__ == '__main__':
    main()
