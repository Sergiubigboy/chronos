"""Regressions around transfers, categories, stock, undo and totals."""
import pytest

from app.core.tools import call
from app.integrations import fx
from app.modules import finance


@pytest.fixture
async def books(fresh_env):
    await call("finance_add_account", {"name": "Cash", "opening_balance": 1000})
    await call("finance_add_account", {"name": "Revolut", "currency": "EUR"})
    finance.set_fx_rate("2026-12-17", 5.0)
    return fresh_env


def money(name):
    return finance.balance(finance._find_account(name)["id"])


async def test_transfer_between_currencies_converts(books):
    r = await call("finance_transfer", {"amount": 100, "from_account": "Cash", "to_account": "Revolut"})
    assert r["message"] == "Am mutat 100 lei (20 €) din Cash în Revolut."
    assert (money("Cash"), money("Revolut")) == (90000, 2000)
    await call("finance_transfer", {"amount": 10, "received": 49, "from_account": "Revolut", "to_account": "Cash"})
    assert (money("Cash"), money("Revolut")) == (94900, 1000)
    assert not (await call("finance_transfer", {"amount": -5, "from_account": "Cash", "to_account": "Revolut"}))["ok"]


async def test_deleting_one_side_of_a_transfer_deletes_both_and_can_be_undone(books):
    await call("finance_transfer", {"amount": 100, "from_account": "Cash", "to_account": "Revolut"})
    tid = books.scalar("SELECT id FROM transactions WHERE kind = 'transfer' AND direction = 'in'")
    assert (await call("finance_delete_transaction", {"id": tid}))["ok"]
    assert (money("Cash"), money("Revolut")) == (100000, 0)
    assert (await call("finance_undo_last"))["ok"]
    assert (money("Cash"), money("Revolut")) == (90000, 2000)


@pytest.mark.parametrize("text,cat", [
    ("magazin alimentar", None), ("plata lunară", None), ("salată", None), ("fanta", None), ("gaz", "casă"), ("facturi gaze", "casă"),
    ("filament PLA", "materiale"), ("proteine", "sală"), ("abonament la sală", "sală"), ("chiria", "casă"), ("cursuri", "cursuri"),
    ("bilete la film", "distracție"), ("factură curent", "casă"),
])
def test_categories_match_words_not_letters(fresh_env, text, cat):
    assert finance.infer_category(text)[0] == cat


async def test_euro_counts_in_totals_flows_and_chart(books):
    await call("finance_add_transaction", {"amount": 50, "direction": "in", "note": "client", "account": "Revolut"})
    s = finance.summary("month")
    assert s["in_minor"] == 25000 and s["total_minor"] == 125000
    assert finance.daily_series(30)[-1]["total_minor"] == 125000 == s["net_worth"]["liquid_minor"]


async def test_buying_stock_is_not_a_loss_and_profit_counts_when_sold(books):
    await call("finance_buy_stock", {"name": "Booster box", "total_cost": 300, "quantity": 3, "project": "pokemon"})
    card = next(p for p in finance.projects_overview() if p["slug"] == "pokemon")
    assert card["month_out"] == 30000 and card["month_profit"] == 0 and card["profit_minor"] == 0
    await call("finance_sell", {"name": "Booster box", "price": 150})
    card = next(p for p in finance.projects_overview() if p["slug"] == "pokemon")
    assert card["month_profit"] == card["profit_minor"] == 5000


async def test_selling_more_than_in_stock_then_undo_keeps_the_count(books):
    await call("finance_buy_stock", {"name": "Tricou", "total_cost": 40, "quantity": 2, "project": "haine"})
    r = await call("finance_sell", {"name": "Tricou", "price": 100, "quantity": 5})
    assert "doar 2" in r["message"] and "+60 lei" in r["message"]
    await call("finance_undo_last")
    assert books.one("SELECT qty_remaining, quantity FROM items") == {"qty_remaining": 2, "quantity": 2}


async def test_deleting_a_sale_puts_the_item_back(books):
    await call("finance_buy_stock", {"name": "Tricou", "total_cost": 40, "quantity": 2, "project": "haine"})
    await call("finance_sell", {"name": "Tricou", "price": 50})
    tid = books.scalar("SELECT id FROM transactions WHERE kind = 'sale'")
    await call("finance_delete_transaction", {"id": tid})
    assert books.scalar("SELECT qty_remaining FROM items") == 2 and not books.scalar("SELECT COUNT(*) FROM sales")
    await call("finance_undo_last")
    assert books.scalar("SELECT qty_remaining FROM items") == 1 and books.scalar("SELECT COUNT(*) FROM sales") == 1
    buy = books.scalar("SELECT id FROM transactions WHERE kind = 'invest'")
    r = await call("finance_delete_transaction", {"id": buy})
    assert not r["ok"] and "vândut deja" in r["message"]


async def test_edit_changes_what_hangs_on_it_and_can_be_undone(books):
    await call("finance_buy_stock", {"name": "Tricou", "total_cost": 40, "quantity": 2, "project": "haine"})
    tid = books.scalar("SELECT id FROM transactions WHERE kind = 'invest'")
    await call("finance_update_transaction", {"id": tid, "amount": 60, "note": "Tricouri"})
    assert books.scalar("SELECT unit_cost_minor FROM items") == 3000
    await call("finance_undo_last")
    assert books.scalar("SELECT unit_cost_minor FROM items") == 2000
    assert not (await call("finance_update_transaction", {"id": tid, "amount": 0}))["ok"]


async def test_moving_a_transaction_to_a_euro_account_converts_it(books):
    r = await call("finance_add_transaction", {"amount": 50, "direction": "out", "note": "hosting"})
    await call("finance_update_transaction", {"id": r["transaction_id"], "account": "Revolut"})
    assert (money("Cash"), money("Revolut")) == (100000, -1000)


async def test_pending_sale_remembers_its_project(books):
    r = await call("finance_sell", {"name": "Rame vechi", "price": 80, "pending": True, "project": "moviris"})
    assert [s["name"] for s in finance.stock("moviris")["sales"]] == ["Rame vechi"]
    await call("finance_settle_sale", {"sale_id": r["sale_id"]})
    assert finance.list_transactions(project="moviris")["transactions"][0]["amount_minor"] == 8000
    await call("finance_undo_last")
    assert books.scalar("SELECT status FROM sales") == "pending" and money("Cash") == 100000


async def test_a_debt_can_move_money_without_being_income(books):
    await call("finance_add_debt", {"person": "Ștefan", "amount": 100, "direction": "owed_to_me", "account": "Cash"})
    assert money("Cash") == 90000 and finance.net_worth()["total_minor"] == 100000
    assert (await call("finance_settle_debt", {"person": "stefan", "account": "Cash"}))["ok"]
    assert money("Cash") == 100000 and finance.summary("month")["in_minor"] == 0
    await call("finance_undo_last")
    assert money("Cash") == 90000 and finance.debts()["owed_to_me_minor"] == 10000


async def test_search_ignores_diacritics(books):
    await call("finance_add_transaction", {"amount": 90, "direction": "out", "note": "Benzină"})
    assert len(finance.list_transactions(query="benzina")["transactions"]) == 1


async def test_pace_needs_history(books):
    assert finance.pace() is None
    await call("finance_add_transaction", {"amount": 3000, "direction": "in", "note": "client", "date": "2026-11-17"})
    assert finance.pace() == pytest.approx(60000 / 30 * 30.44, abs=1)


def test_bnr_page():
    xml = '<DataSet xmlns="http://www.bnr.ro/xsd"><Body><Cube date="2026-12-17"><Rate currency="AUD">3.1</Rate>' \
          '<Rate currency="EUR">5.0923</Rate></Cube></Body></DataSet>'
    assert fx.parse(xml) == ("2026-12-17", 5.0923)
    assert fx.parse("<html>altceva</html>") is None
