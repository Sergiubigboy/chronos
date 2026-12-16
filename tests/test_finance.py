import pytest

from app.agent.quickparse import parse
from app.core.tools import ToolContext, call
from app.modules import finance


@pytest.mark.parametrize("text,tool,args", [
    ("am dat 45 de lei pe filament", "finance_add_transaction", {"amount": 45.0, "direction": "out", "note": "filament"}),
    ("Am cheltuit 12,50 lei la kebab", "finance_add_transaction", {"amount": 12.5, "direction": "out", "note": "kebab"}),
    ("am plătit 30 pe benzină de pe card", "finance_add_transaction", {"amount": 30.0, "direction": "out", "note": "benzină", "account": "card"}),
    ("am primit 200 de lei de la Andrei", "finance_add_transaction", {"amount": 200.0, "direction": "in", "note": "Andrei"}),
    ("am dat 20 euro pe hosting", "finance_add_transaction", {"amount": 20.0, "direction": "out", "note": "hosting", "currency": "EUR"}),
    ("am cumpărat filament cu 89 lei", "finance_add_transaction", {"amount": 89.0, "direction": "out", "note": "filament"}),
    ("am vândut boosterul cu 120 pe Vinted", "finance_sell", {"name": "boosterul", "price": 120.0, "platform": "Vinted"}),
    ("anulează", "finance_undo_last", {}),
    ("cântăresc 73,4 kg", "health_log_weight", {"kg": 73.4}),
    ("jurnal: azi a fost o zi bună", "journal_add", {"text": "azi a fost o zi bună"}),
])
def test_quickparse(text, tool, args):
    assert parse(text) == (tool, args)


@pytest.mark.parametrize("text", ["ce mai faci?", "cât am cheltuit luna asta?", "pune muzică", "am dat de el ieri"])
def test_quickparse_leaves_questions_to_brain(text):
    assert parse(text) is None


async def test_expense_flow_and_undo(fresh_env):
    await call("finance_add_account", {"name": "Cash", "kind": "cash", "opening_balance": 100})
    await call("finance_add_account", {"name": "Card", "kind": "card"})
    tool, args = parse("am dat 45 de lei pe filament")
    r = await call(tool, args, ToolContext(channel="telegram"))
    assert r["ok"] and r["message"].startswith("−45 lei · filament · Print 3D · Cash")
    tx = fresh_env.one("SELECT * FROM transactions WHERE id = ?", (r["transaction_id"],))
    assert tx["amount_minor"] == 4500 and tx["category"] == "materiale" and tx["source"] == "telegram"
    assert finance.balance(tx["account_id"]) == 5500
    u = await call("finance_undo_last")
    assert u["ok"] and "Am anulat" in u["message"]
    assert finance.balance(tx["account_id"]) == 10000


async def test_eur_on_ron_account_uses_saved_rate(fresh_env):
    await call("finance_add_account", {"name": "Cash"})
    finance.set_fx_rate("2026-12-17", 4.9750)
    r = await call("finance_add_transaction", {"amount": 20, "direction": "out", "note": "hosting", "currency": "EUR"})
    tx = fresh_env.one("SELECT * FROM transactions WHERE id = ?", (r["transaction_id"],))
    assert tx["amount_minor"] == 9950 and tx["fx_rate_milli"] == 4975 and "(20 €)" in tx["note"]


async def test_stock_sale_profit_and_project_report(fresh_env):
    await call("finance_add_account", {"name": "Revolut", "kind": "revolut", "opening_balance": 1000})
    await call("finance_buy_stock", {"name": "Booster box Pokémon", "total_cost": 300, "quantity": 2})
    tool, args = parse("am vândut boosterul cu 220 pe Vinted")
    r = await call(tool, {**args, "fees": 10})
    assert "profit +60 lei" in r["message"]
    st = finance.stock()
    assert st["items"][0]["qty_remaining"] == 1 and st["stock_cost_minor"] == 15000
    pk = next(p for p in finance.project_profit() if p["slug"] == "pokemon")
    # −300 bought, +210 received, +150 stock still on the shelf = +60
    assert pk["profit_minor"] == 6000
    s = finance.summary("month")
    assert s["out_minor"] == 0          # buying stock is not spending
    assert s["in_minor"] == 21000      # the sale; the opening balance is an adjustment
    await call("finance_undo_last")
    assert finance.stock()["items"][0]["qty_remaining"] == 2


async def test_transfer_is_neutral_and_debts(fresh_env):
    await call("finance_add_account", {"name": "Cash", "opening_balance": 500})
    await call("finance_add_account", {"name": "Card"})
    await call("finance_transfer", {"amount": 200, "from_account": "cash", "to_account": "card"})
    f = finance.flows("2026-12-01", "2026-12-31")
    assert f["out_minor"] == 0
    await call("finance_add_debt", {"person": "Andrei", "amount": 100, "direction": "owed_to_me"})
    nw = finance.net_worth()
    assert nw["liquid_minor"] == 50000 and nw["total_minor"] == 60000
    r = await call("finance_settle_debt", {"person": "andrei"})
    assert r["ok"]
    assert "Raport bani" in finance.report_text("month")


async def test_goal_progress(fresh_env):
    await call("finance_add_account", {"name": "Cash", "opening_balance": 14925})
    finance.set_fx_rate("2026-12-17", 4.975)
    g = finance.goal_progress()
    assert g["have_eur_minor"] == 300000 and g["pct"] == 10.0
