from concurrent.futures import ThreadPoolExecutor

import pytest

from order_check import Booking, Item, Order, OrderBook, Row, Unclear, Verdict, check_order, read_quantity, to_pieces
from product_check import Attribute, check_attribute, check_card

BOLT = Item("B1", "Bolt")
NUT = Item("N1", "Nut", pack_size=100)
ITEMS = {"B1": BOLT, "N1": NUT}
HISTORY = {"B1": [500, 400, 500], "N1": [500]}


def order(*rows, customer="Acme", reference="PO-1"):
    return Order(customer, reference, tuple(Row(i, qty, text) for i, (qty, text) in enumerate(rows, 1)))


def said(line=1, sku="B1", pieces=500, confidence="high"):
    return {"line": line, "sku": sku, "pieces": pieces, "confidence": confidence}


def one(qty="500", answers=None, history=HISTORY, **kw):
    return check_order(order((qty, "Bolt")), [said()] if answers is None else answers, ITEMS, history, **kw)


# reading the quantity


@pytest.mark.parametrize("text, want", [("500", (500, "")), (" 5 pk. ", (5, "pk")), ("20 pcs", (20, "pcs")), ("20pcs.", (20, "pcs"))])
def test_reads_plain_quantities(text, want):
    assert read_quantity(text) == want


@pytest.mark.parametrize("text", ["2.000", "2,000", "1.250.000", "2.000 pcs"])
def test_a_thousands_separator_is_never_guessed(text):
    with pytest.raises(Unclear, match="thousands"):
        read_quantity(text)


@pytest.mark.parametrize("text", ["", "0", "-5", "5-10", "2.5", "about 500", "5 pk 2", "²"])
def test_unreadable_quantities_are_unclear(text):
    with pytest.raises(Unclear, match="cannot read"):
        read_quantity(text)


def test_packs_use_the_item_master():
    assert to_pieces("5 pk.", NUT) == 500
    assert to_pieces("5", NUT) == 5


def test_a_missing_pack_size_is_not_guessed():
    with pytest.raises(Unclear, match="no pack size"):
        to_pieces("5 pk.", BOLT)


def test_an_unknown_unit_is_not_guessed():
    with pytest.raises(Unclear, match="unknown unit 'pallets'"):
        to_pieces("5 pallets", NUT)


# checking lines


def test_a_normal_line_passes():
    result = one()
    assert result.ready
    assert (result.findings[0].sku, result.findings[0].pieces) == ("B1", 500)


def test_high_confidence_does_not_hide_an_unusual_quantity():
    result = one("5000", [said(pieces=5000)])
    assert not result.ready
    assert result.findings[0].why == "5000 pieces, usually 500"


@pytest.mark.parametrize("pieces, verdict", [(1499, "OK"), (1500, "REVIEW"), (167, "OK"), (166, "REVIEW")])
def test_the_limit_is_three_times_the_usual(pieces, verdict):
    assert one(str(pieces), [said(pieces=pieces)]).findings[0].verdict == verdict


def test_the_median_ignores_one_old_huge_order():
    assert one("5000", [said(pieces=5000)], {"B1": [500, 500, 90000]}).findings[0].verdict is Verdict.REVIEW


def test_the_document_beats_the_model_on_quantity():
    result = check_order(order(("5 pk.", "Nut")), [said(sku="N1", pieces=5)], ITEMS, HISTORY)
    assert result.findings[0].why == "the model says 5 pieces, the document says 500"
    assert result.findings[0].pieces == 500


@pytest.mark.parametrize(
    "answers, why",
    [
        ([], "skipped"),
        ([said(), said()], "two answers"),
        ([said(sku="X9")], "not in the item master"),
        ([said(sku=None)], "not in the item master"),
        ([said(confidence="medium")], "not sure"),
        ([{"line": 1, "sku": "B1", "pieces": 500}], "not sure"),
        ([said(pieces="500")], "the document says 500"),
    ],
)
def test_doubts_go_to_a_person(answers, why):
    result = one(answers=answers)
    assert result.findings[0].verdict is Verdict.REVIEW
    assert why in result.findings[0].why


@pytest.mark.parametrize("history", [{}, {"B1": []}])
def test_a_first_order_of_an_item_goes_to_a_person(history):
    assert "never ordered" in one(history=history).findings[0].why


def test_an_invented_line_stops_the_order():
    result = one(answers=[said(), said(line=7)])
    assert result.findings[0].verdict is Verdict.OK
    assert not result.ready
    assert result.problems == ("the model invented line 7",)


def test_an_order_without_lines_is_not_ready():
    result = check_order(order(), [], ITEMS, HISTORY)
    assert not result.ready and result.problems


def test_two_lines_with_one_number_stop_the_order():
    twice = Order("Acme", "PO-1", (Row(1, "500", "Bolt"), Row(1, "500", "Bolt")))
    assert not check_order(twice, [said()], ITEMS, HISTORY).ready


def test_a_factor_below_two_is_refused():
    with pytest.raises(ValueError):
        one(factor=1)


# booking


@pytest.fixture
def book(tmp_path):
    return OrderBook(str(tmp_path / "orders.db"))


def test_the_same_mail_is_booked_once(book):
    assert book.book(order(("500", "Bolt")), one()) is Booking.BOOKED
    assert book.book(order(("500", " Bolt "), customer="ACME ", reference="po-1"), one()) is Booking.DUPLICATE
    assert book.count() == 1


def test_a_changed_order_with_the_same_number_is_a_conflict(book):
    book.book(order(("500", "Bolt")), one())
    assert book.book(order(("600", "Bolt")), one("600", [said(pieces=600)])) is Booking.CONFLICT
    assert book.count() == 1


def test_the_same_number_from_another_customer_is_a_new_order(book):
    book.book(order(("500", "Bolt")), one())
    assert book.book(order(("500", "Bolt"), customer="Borg"), one()) is Booking.BOOKED


def test_a_doubtful_order_waits_for_a_name(book):
    doubtful = one("5000", [said(pieces=5000)])
    big = order(("5000", "Bolt"))
    assert book.book(big, doubtful) is Booking.HELD
    assert book.book(big, doubtful, approved_by="  ") is Booking.HELD
    assert book.count() == 0
    assert book.book(big, doubtful, approved_by="Jo") is Booking.BOOKED


def test_a_name_cannot_book_twice(book):
    book.book(order(("500", "Bolt")), one())
    assert book.book(order(("500", "Bolt")), one(), approved_by="Jo") is Booking.DUPLICATE


@pytest.mark.parametrize("answers", [[], [said(), said(line=7)]])
def test_a_name_cannot_book_an_incomplete_or_invented_reading(book, answers):
    assert book.book(order(("500", "Bolt")), one(answers=answers), approved_by="Jo") is Booking.HELD


@pytest.mark.parametrize("missing", [{"reference": " "}, {"customer": ""}])
def test_no_order_number_or_customer_means_a_person(book, missing):
    assert book.book(order(("500", "Bolt"), **missing), one(), approved_by="Jo") is Booking.HELD


def test_a_result_for_another_order_is_refused(book):
    with pytest.raises(ValueError):
        book.book(order(("500", "Bolt"), ("5", "Nut")), one())


def test_twenty_workers_book_one_order(tmp_path):
    path = str(tmp_path / "orders.db")
    OrderBook(path)
    result = one()

    def work(_):
        return OrderBook(path).book(order(("500", "Bolt")), result)

    with ThreadPoolExecutor(20) as pool:
        outcomes = list(pool.map(work, range(20)))
    assert outcomes.count(Booking.BOOKED) == 1
    assert outcomes.count(Booking.DUPLICATE) == 19


# product cards

SOURCES = {"price list": "WRP HND 18X1500 80GA CLR 4/CS", "web": "Core diameter 3 in. Ships in 2 days."}
GLOSSARY = {"clr": "clear", "18x1500": "in ft x"}


def attribute(value, source="price list", quote="18X1500"):
    return check_attribute(Attribute("a", value, source, quote), SOURCES, GLOSSARY)


def test_supported_values_pass():
    assert attribute("18 in x 1,500 ft") is None
    assert attribute("Clear", quote="CLR") is None
    assert attribute("3 in", "web", "Core diameter 3 in") is None


@pytest.mark.parametrize(
    "value, source, quote, why",
    [
        ("3 in", "", "", "no source"),
        ("3 in", "price list", " ", "no source"),
        ("3 in", "catalogue", "3 in", "was not supplied"),
        ("3 in", "price list", "3 in", "is not in the price list"),
        ("20 in", "price list", "18X1500", "the number 20"),
        ("18 cm", "price list", "18X1500", "'cm' is not in"),
        ("Black", "price list", "CLR", "'black' is not in"),
        ("", "price list", "CLR", "empty"),
        ("80 microns", "price list", "80GA", "'microns' is not in"),
    ],
)
def test_unsupported_values_go_to_a_person(value, source, quote, why):
    assert why in attribute(value, source, quote)


def test_a_card_reports_every_attribute():
    card = [Attribute("Color", "Clear", "price list", "CLR"), Attribute("Core", "3 in")]
    assert check_card(card, SOURCES, GLOSSARY) == {"Color": None, "Core": "no source given"}
    with pytest.raises(ValueError):
        check_card([card[0], card[0]], SOURCES, GLOSSARY)
