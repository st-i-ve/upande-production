from upande_production.plan_workflow import setup


def execute():
	"""The Production Plan Form approval workflow (Draft -> Pending Approval -> Approved -> Pending
	Verification -> Verified, or Rejected). A site that already runs it under upande_agriculture keeps it:
	setup() rewrites the same states and transitions."""
	setup()
