"""Approvals and points (milestone 11)."""

import pytest
from django.db import DatabaseError, transaction

from hub.audit.models import AuditLog
from hub.chores.approvals import ApprovalError, approve, reject
from hub.chores.models import Chore, ChoreCompletion, LedgerError, PointsTransaction

from .conftest import FROZEN_NOW

pytestmark = pytest.mark.usefixtures("household", "frozen_now")

TODAY = FROZEN_NOW.date()
HX = {"HTTP_HX_REQUEST": "true"}


def chore(household, slugs=("elias",), **kw):
    kw.setdefault("title", "Feed the cat")
    kw.setdefault("points", 2)
    kw.setdefault("starts_on", TODAY)
    c = Chore.objects.create(**kw)
    c.assignees.set([household[s] for s in slugs])
    return c


def done(household, c, slug="elias", day=TODAY):
    return ChoreCompletion.objects.create(
        chore=c, profile=household[slug], occurrence_date=day, marked_done_at=FROZEN_NOW
    )


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def review(client, action, completion=None):
    data = {"action": action}
    if completion is not None:
        data["completion"] = str(completion.pk)
    return client.post("/chores/approvals/review", data, **HX)


def balance(household, slug):
    return PointsTransaction.objects.balance_for(household[slug])


# --- Service ------------------------------------------------------------------------


def test_approve_pays_once_and_is_audited(household):
    c = done(household, chore(household, points=3))
    approve(c.pk, household["scott"])
    c.refresh_from_db()
    assert c.status == "approved" and c.reviewed_by == household["scott"]
    assert balance(household, "elias") == 3
    entry = AuditLog.objects.get(action="chore.approve")
    assert entry.actor_label == "Scott" and entry.metadata["points"] == 3
    with pytest.raises(ApprovalError, match="already reviewed"):
        approve(c.pk, household["kathleen"])
    assert balance(household, "elias") == 3  # no double award


def test_reject_pays_nothing_and_is_audited(household):
    c = done(household, chore(household))
    reject(c.pk, household["kathleen"], note="Bowl is still empty")
    c.refresh_from_db()
    assert c.status == "rejected" and c.review_note == "Bowl is still empty"
    assert balance(household, "elias") == 0
    assert AuditLog.objects.filter(action="chore.reject").count() == 1


def test_kids_cannot_review_and_nobody_reviews_their_own(household):
    c = done(household, chore(household))
    with pytest.raises(ApprovalError, match="Only parents"):
        approve(c.pk, household["aiden"])
    own = done(household, chore(household, ("scott",), title="Mow"), slug="scott")
    with pytest.raises(ApprovalError, match="your own"):
        approve(own.pk, household["scott"])


def test_ledger_is_append_only(household):
    c = done(household, chore(household))
    approve(c.pk, household["scott"])
    entry = PointsTransaction.objects.get()
    with pytest.raises(LedgerError):
        entry.save()
    with pytest.raises(LedgerError):
        entry.delete()
    with pytest.raises(LedgerError):
        PointsTransaction.objects.all().delete()
    with pytest.raises(LedgerError):
        PointsTransaction.objects.update(delta=100)


def test_database_blocks_ledger_rewrites(household):
    c = done(household, chore(household))
    approve(c.pk, household["scott"])
    from django.db import connection

    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
        cur.execute("UPDATE chores_pointstransaction SET delta = 999")
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
        cur.execute("DELETE FROM chores_pointstransaction")
    assert balance(household, "elias") == 2


def test_one_ledger_entry_per_completion(household):
    c = done(household, chore(household))
    approve(c.pk, household["scott"])
    with pytest.raises(DatabaseError), transaction.atomic():
        PointsTransaction.objects.create(
            profile=household["elias"], delta=2, reason="chore_approved", completion=c
        )


def test_balances(household):
    a = done(household, chore(household, points=2))
    b = done(household, chore(household, ("brian",), title="Trash", points=3), slug="brian")
    approve(a.pk, household["scott"])
    approve(b.pk, household["scott"])
    PointsTransaction.objects.create(
        profile=household["elias"], delta=-1, reason="manual_adjust", created_by=household["scott"]
    )
    balances = PointsTransaction.objects.balances()
    assert balances[household["elias"].pk] == 1
    assert balances[household["brian"].pk] == 3


# --- Kid side -----------------------------------------------------------------------


def test_no_approval_chore_pays_immediately_and_cannot_be_undone(client, household):
    c = chore(household, requires_approval=False, points=4)
    enter_pin(client, "elias")
    client.post(f"/chores/{c.pk}/mark", {"action": "done"}, **HX)
    assert balance(household, "elias") == 4
    html = client.post(f"/chores/{c.pk}/mark", {"action": "undo"}, **HX).content.decode()
    assert ChoreCompletion.objects.count() == 1 and balance(household, "elias") == 4
    assert "Undo" not in html and "4 points" in html


def test_redo_after_rejection_can_be_undone_and_approved(client, household):
    c = chore(household)
    reject(done(household, c).pk, household["scott"])
    enter_pin(client, "elias")
    client.post(f"/chores/{c.pk}/mark", {"action": "done"}, **HX)
    completion = ChoreCompletion.objects.get()
    assert completion.status == "pending" and completion.reviewed_by is None
    approve(completion.pk, household["kathleen"])
    assert balance(household, "elias") == 2


def test_kid_view_shows_balance(client, household):
    c = done(household, chore(household, points=5))
    approve(c.pk, household["scott"])
    enter_pin(client, "elias")
    assert "⭐ 5 points" in client.get("/me").content.decode()


def test_family_view_shows_kid_balances(client, household):
    approve(done(household, chore(household, points=7)).pk, household["scott"])
    html = client.get("/").content.decode()
    assert "⭐ 7" in html and "⭐ 0" in html


# --- Parent queue -------------------------------------------------------------------


def test_queue_needs_parent(client, household):
    assert client.get("/chores/approvals")["Location"] == "/"
    enter_pin(client, "brian")
    assert client.get("/chores/approvals").status_code == 403
    c = done(household, chore(household))
    assert review(client, "approve", c).status_code == 403
    assert balance(household, "elias") == 0


def test_parent_person_view_shows_pending_count(client, household):
    done(household, chore(household))
    done(household, chore(household, ("brian",), title="Trash"), slug="brian")
    enter_pin(client, "kathleen")
    html = client.get("/me").content.decode()
    assert 'href="/chores/approvals"' in html and 'class="count-badge">2<' in html


def test_queue_lists_and_approves(client, household):
    c = done(household, chore(household, points=2))
    enter_pin(client, "scott")
    html = client.get("/chores/approvals").content.decode()
    assert "Feed the cat" in html and "Elias" in html and "1 waiting" in html
    html = review(client, "approve", c).content.decode()
    assert "Nothing waiting" in html and "<html" not in html
    assert balance(household, "elias") == 2


def test_queue_reject(client, household):
    c = done(household, chore(household))
    enter_pin(client, "kathleen")
    review(client, "reject", c)
    c.refresh_from_db()
    assert c.status == "rejected"


def test_approve_all(client, household):
    done(household, chore(household, points=2))
    done(household, chore(household, ("brian",), title="Trash", points=3), slug="brian")
    enter_pin(client, "scott")
    html = review(client, "approve_all").content.decode()
    assert "Approved 2." in html
    assert balance(household, "elias") == 2 and balance(household, "brian") == 3
    assert AuditLog.objects.filter(action="chore.approve").count() == 2


def test_stale_approve_shows_message(client, household):
    c = done(household, chore(household))
    approve(c.pk, household["kathleen"])
    enter_pin(client, "scott")
    html = review(client, "approve", c).content.decode()
    assert "already reviewed" in html
    assert balance(household, "elias") == 2


@pytest.mark.parametrize(
    "data", [{"action": "approve"}, {"action": "approve", "completion": "x"}, {"action": "explode"}]
)
def test_bad_review_input(client, data):
    enter_pin(client, "scott")
    assert client.post("/chores/approvals/review", data, **HX).status_code == 400
