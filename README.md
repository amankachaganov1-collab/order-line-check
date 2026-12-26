# order-line-check

An AI reads a purchase order and is sure about every line. One of them is ten times the usual quantity.

```
python demo.py
```

```
line wrote                             model    checked  why
1    500 Hex bolt M10x40 8.8 zinc      high     OK       500 pieces, usually 500
2    2000 Washer 10.5 zinc plated      high     REVIEW   2000 pieces, usually 200
3    5 pk. Nut M10                     high     OK       500 pieces, usually 500
4    2.000 HSS drill 8.5               high     REVIEW   '2.000' is thousands in one country and a decimal in another
5    50 Nitrile gloves size 9          nothing  REVIEW   the model skipped this line

first mail      BOOKED
same mail       DUPLICATE
changed order   CONFLICT  a person decides whether it replaces the first
```

Python 3.11+, standard library only, no API key.

## The idea

"High confidence" answers one question: is this the right item? It does not say that the quantity makes sense. So the
model proposes, and `order_check.py` decides from the document, the item master and past orders:

- The quantity is read again from the document. The pack size comes from the item master, never from the model.
- Three times more or less than this customer's usual quantity goes to a person. So does a first order of an item.
- A line the model skipped or invented stops the order.
- One customer order number becomes one ERP order, even when the mail arrives twice or 20 workers read it at once.
- A person can accept a doubtful line by name. Nobody can book the same order twice.

`product_check.py` does the same for product cards written from a supplier's price list. Every attribute must quote text
that really says it:

```
HW18-80 STR WRP HND 18X1500 80GA CLR 4/CS 38.20

Color             Clear             OK
Core              3 in              REVIEW  no source given
Case              6 rolls           REVIEW  the number 6 is not in '4/CS'
```

The check can only make the model's answer stricter. It never turns a doubt into a yes.

## Limits

- The orders, items and model answers are written by hand. No LLM runs here, so this says nothing about how often a real
  model is wrong.
- It starts after the text has been extracted. Scans and PDFs need that step first.
- "Usual" is a median with one factor for all items. Seasonal items and big projects need their own rule.
- Prices and delivery dates are not checked yet.
- The ERP is a SQLite table here.

## Tests

```
pip install pytest
python -m pytest
python break_it.py
```

62 tests. `break_it.py` breaks the code in 24 ways, one at a time, to see whether the tests notice. They catch all 24.

Built with an AI coding agent. MIT license.
