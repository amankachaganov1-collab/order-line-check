"""python demo.py - no install, no API key. The orders and the model's answers are written by hand."""
import sys

from order_check import Item, Order, OrderBook, Row, check_order
from product_check import Attribute, check_card

ITEMS = {
    i.sku: i
    for i in (
        Item("40-1040", "Hex bolt M10x40 8.8 zinc"),
        Item("52-1050", "Washer 10.5 zinc"),
        Item("44-1010", "Hex nut M10 zinc", pack_size=100),
        Item("71-0085", "HSS drill 8.5 mm"),
        Item("90-0009", "Nitrile glove size 9"),
    )
}
HISTORY = {
    "40-1040": [500, 400, 500],
    "52-1050": [200, 200, 300],
    "44-1010": [500, 500],
    "71-0085": [20, 10, 20],
    "90-0009": [50, 100],
}
ORDER = Order(
    "Nordhaven Machine Works",
    "PO-5107",
    (
        Row(1, "500", "Hex bolt M10x40 8.8 zinc"),
        Row(2, "2000", "Washer 10.5 zinc plated"),
        Row(3, "5 pk.", "Nut M10"),
        Row(4, "2.000", "HSS drill 8.5"),
        Row(5, "50", "Nitrile gloves size 9"),
    ),
)
MODEL = [
    {"line": 1, "sku": "40-1040", "pieces": 500, "confidence": "high"},
    {"line": 2, "sku": "52-1050", "pieces": 2000, "confidence": "high"},
    {"line": 3, "sku": "44-1010", "pieces": 500, "confidence": "high"},
    {"line": 4, "sku": "71-0085", "pieces": 2000, "confidence": "high"},
]
PRICE_LIST = "HW18-80 STR WRP HND 18X1500 80GA CLR 4/CS 38.20"
CARD = [
    Attribute("Width and length", "18 in x 1,500 ft", "price list", "18X1500"),
    Attribute("Gauge", "80", "price list", "80GA"),
    Attribute("Color", "Clear", "price list", "CLR"),
    Attribute("Core", "3 in"),
    Attribute("Case", "6 rolls", "price list", "4/CS"),
]
GLOSSARY = {"18x1500": "in ft x", "clr": "clear", "4/cs": "rolls"}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    result = check_order(ORDER, MODEL, ITEMS, HISTORY)
    said = {a["line"]: a["confidence"] for a in MODEL}
    print(f"1. Order {ORDER.reference}, as the customer wrote it\n")
    print(f"{'line':<5}{'wrote':<34}{'model':<9}{'checked':<9}why")
    for row, finding in zip(ORDER.rows, result.findings):
        print(f"{row.line:<5}{row.qty + ' ' + row.text:<34}{said.get(row.line, 'nothing'):<9}{finding.verdict:<9}{finding.why}")

    print("\n2. The same mail arrives twice, then once more with a changed line\n")
    book = OrderBook(":memory:")
    good = Order(ORDER.customer, ORDER.reference, (ORDER.rows[0], ORDER.rows[2]))
    read = check_order(good, [MODEL[0], MODEL[2]], ITEMS, HISTORY)
    changed = Order(ORDER.customer, " po-5107", (Row(1, "600", ORDER.rows[0].text), ORDER.rows[2]))
    reread = check_order(changed, [{**MODEL[0], "pieces": 600}, MODEL[2]], ITEMS, HISTORY)
    print(f"first mail      {book.book(good, read)}")
    print(f"same mail       {book.book(good, read)}")
    print(f"changed order   {book.book(changed, reread)}  a person decides whether it replaces the first")
    print(f"orders in ERP   {book.count()}")

    print(f"\n3. A product card made from the price list row\n   {PRICE_LIST}\n")
    for attribute, problem in zip(CARD, check_card(CARD, {"price list": PRICE_LIST}, GLOSSARY).values()):
        print(f"{attribute.name:<18}{attribute.value:<18}{'REVIEW  ' + problem if problem else 'OK'}")


if __name__ == "__main__":
    main()
