import base64
import json
from types import SimpleNamespace

import pytest

import main


class FakeBilling:
    def __init__(self, enabled=True, fail=False):
        self.enabled, self.fail, self.updates = enabled, fail, []

    def get_project_billing_info(self, name):
        return SimpleNamespace(billing_enabled=self.enabled)

    def update_project_billing_info(self, name, project_billing_info):
        if self.fail:
            raise RuntimeError("API down")
        self.updates.append((name, project_billing_info.billing_account_name))


def event(**budget):
    data = base64.b64encode(json.dumps(budget).encode()).decode()
    return SimpleNamespace(data={"message": {"data": data}})


def test_spend_under_budget_leaves_billing_on():
    billing = FakeBilling()
    assert main.handle(event(costAmount=24.99, budgetAmount=25), "demo", billing) == "under budget"
    assert billing.updates == []


@pytest.mark.parametrize("cost", [25, 40.5])
def test_spend_at_or_over_budget_unlinks_billing_from_this_project_only(cost):
    billing = FakeBilling()
    assert main.handle(event(costAmount=cost, budgetAmount=25), "demo", billing) == "billing disabled"
    assert billing.updates == [("projects/demo", "")]


def test_forecast_alone_does_not_cut_off_billing():
    billing = FakeBilling()
    main.handle(event(costAmount=5, budgetAmount=25, forecastThresholdExceeded=1.0), "demo", billing)
    assert billing.updates == []


def test_repeat_message_after_cutoff_does_nothing():
    billing = FakeBilling(enabled=False)
    assert main.handle(event(costAmount=30, budgetAmount=25), "demo", billing) == "already disabled"
    assert billing.updates == []


@pytest.mark.parametrize("bad", [{}, {"costAmount": 30}, {"costAmount": 30, "budgetAmount": 0},
                                 {"costAmount": "x", "budgetAmount": 25}])
def test_message_that_is_not_a_budget_update_is_ignored(bad):
    billing = FakeBilling()
    assert main.handle(event(**bad), "demo", billing) == "ignored"
    assert billing.updates == []


def test_failed_cutoff_raises_so_pubsub_retries():
    with pytest.raises(RuntimeError):
        main.handle(event(costAmount=30, budgetAmount=25), "demo", FakeBilling(fail=True))
