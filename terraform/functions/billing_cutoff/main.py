"""Disable billing on this project when its actual spend reaches the budget.

Budget messages arrive through Pub/Sub several times a day whether or not a
threshold was crossed, so the amounts are compared here.
"""

import base64
import json
import os

import functions_framework
from google.cloud import billing_v1


def handle(event, project_id, billing):
    try:
        message = json.loads(base64.b64decode(event.data["message"]["data"]))
        cost, budget = float(message["costAmount"]), float(message["budgetAmount"])
    except (KeyError, TypeError, ValueError):
        return "ignored"
    if budget <= 0:
        return "ignored"
    if cost < budget:
        return "under budget"
    name = f"projects/{project_id}"
    if not billing.get_project_billing_info(name=name).billing_enabled:
        return "already disabled"
    # An empty account name unlinks billing. An error here propagates, so Pub/Sub retries.
    billing.update_project_billing_info(
        name=name, project_billing_info=billing_v1.ProjectBillingInfo(billing_account_name="")
    )
    return "billing disabled"


@functions_framework.cloud_event
def billing_cutoff(event):
    result = handle(event, os.environ["TARGET_PROJECT_ID"], billing_v1.CloudBillingClient())
    print(json.dumps({"severity": "INFO", "message": f"billing cutoff: {result}"}))
