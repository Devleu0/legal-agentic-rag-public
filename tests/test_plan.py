from legal_agentic_rag.plan import make_plan

TODAY = "2026-10-17"


def texts(plan):
    return [step.text for step in plan.steps]


def test_small_workplaces_get_notice_pay_but_no_remedy_application():
    plan = make_plan("dismissal", {"workplace_size": "4명 이하", "start_date": "2026-03-02", "dismissal_date": "2026-10-15"}, today=TODAY)
    assert not any("구제신청" in text for text in texts(plan))
    assert any("해고예고수당" in text for text in texts(plan))
    assert "시행령 별표 1" in plan.diagnosis[0]


def test_under_three_months_there_is_no_notice_pay_and_written_notice_still_applies():
    plan = make_plan(
        "dismissal",
        {"workplace_size": "5명 이상", "start_date": "2026-08-17", "dismissal_date": "2026-10-17", "written_notice": "아니요"},
        "수습 기간이라며 오늘까지만 나오래요",
        TODAY,
    )
    assert not any("해고예고수당" in text for text in texts(plan))
    assert plan.steps[0].deadline == "2027-01-17까지(해고일부터 3개월)"
    assert any("근속 기간과 관계없이" in line for line in plan.diagnosis)
    assert any("수습" in line for line in plan.diagnosis)


def test_a_passed_deadline_points_to_court_instead():
    plan = make_plan("dismissal", {"workplace_size": "5명 이상", "start_date": "2024-03-04", "dismissal_date": "2026-05-29"}, today=TODAY)
    assert any("2026-08-29" in line and "지났습니다" in line for line in plan.diagnosis)
    assert "해고무효확인" in plan.steps[0].text


def test_unknown_size_makes_the_remedy_a_condition():
    plan = make_plan("dismissal", {"workplace_size": "모르겠어요", "dismissal_date": "2026-10-10"}, today=TODAY)
    assert plan.steps[0].text.startswith("상시 근로자가 5명 이상이라면")


def test_severance_turns_on_tenure_and_hours():
    assert "1년 미만" in make_plan("severance", {"start_date": "2025-11-03", "end_date": "2026-10-02", "weekly_hours": "15시간 이상"}, today=TODAY).diagnosis[0]
    assert "15시간 미만" in make_plan("severance", {"start_date": "2024-09-07", "end_date": "2026-09-27", "weekly_hours": "15시간 미만"}, today=TODAY).diagnosis[0]
    eligible = make_plan("severance", {"start_date": "2025-09-01", "end_date": "2026-09-30", "weekly_hours": "15시간 이상"}, today=TODAY)
    assert "받을 수 있습니다" in eligible.diagnosis[0] and eligible.steps


def test_renewal_request_window_is_counted_from_the_end_date():
    soon = make_plan("renewal", {"contract_end": "2026-12-31", "renewal_used": "아니요"}, today=TODAY)
    assert soon.steps[0].deadline == "2026-06-30부터 2026-10-31 전까지 (남은 날 14일)"
    late = make_plan("renewal", {"contract_end": "2026-11-30", "renewal_used": "아니요"}, "한 달 전에 나가 달래요", TODAY)
    assert any("묵시적으로 갱신" in line for line in late.diagnosis)
    used = make_plan("renewal", {"contract_end": "2027-04-30", "renewal_used": "네"}, today=TODAY)
    assert "한 번만" in used.diagnosis[0]


def test_deposit_steps_follow_moving_out_and_auctions():
    moved = make_plan("deposit_return", {"contract_end": "2026-08-31", "moved_out": "네"}, today=TODAY)
    assert any("잃었을 수 있습니다" in line for line in moved.diagnosis)
    assert any(text.startswith("지금이라도") for text in texts(moved))
    auction = make_plan("deposit_return", {"contract_end": "2027-05-31", "registered": "네"}, "집이 경매로 넘어간대요", TODAY)
    assert any("배당요구" in text for text in texts(auction))
    assert "민사집행법 제88조" in auction.articles


def test_a_notice_deadline_already_passed_is_not_given_as_a_step():
    plan = make_plan("deposit_return", {"contract_end": "2026-10-31", "moved_out": "아니요"}, today=TODAY)
    assert not any("만료 2개월 전까지" in text for text in texts(plan))
    assert any("2026-08-31" in line and "지났습니다" in line for line in plan.diagnosis)


def test_wages_can_be_claimed_in_small_workplaces():
    plan = make_plan("unpaid_wages", {"still_employed": "네", "workplace_size": "4명 이하"}, today=TODAY)
    assert any("4명 이하 사업장에도" in line for line in plan.diagnosis)
    assert "진정" in plan.steps[0].text
    assert "할 일" in plan.text() and plan.text().count("\n1. ") == 1


def test_steps_name_where_to_go_and_legal_aid_is_always_offered():
    small = make_plan("dismissal", {"workplace_size": "4명 이하", "start_date": "2026-03-02", "dismissal_date": "2026-10-15"}, today=TODAY)
    assert [a["id"] for a in small.to_dict()["agencies"]] == ["moel", "klac"]  # no labor commission
    large = make_plan("dismissal", {"workplace_size": "5명 이상", "start_date": "2026-06-01", "dismissal_date": "2026-10-16"}, today=TODAY)
    assert [a["id"] for a in large.to_dict()["agencies"]] == ["nlrc", "moel", "klac"]
    insured = make_plan("deposit_return", {"contract_end": "2026-09-15", "moved_out": "아니요"}, "전세보증보험에 들어 있는데", TODAY)
    assert "hug" in [a["id"] for a in insured.to_dict()["agencies"]]
    assert all(a["url"].startswith("https://") for a in insured.to_dict()["agencies"])


def test_three_months_ending_on_a_weekend_run_to_the_next_weekday():
    # 2026-10-16 + 3 months is Saturday 2027-01-16, so the last day is Monday 2027-01-18.
    facts = {"workplace_size": "5명 이상", "start_date": "2024-03-04", "dismissal_date": "2026-10-16"}
    assert make_plan("dismissal", facts, today="2027-01-15").steps[0].deadline == "2027-01-16까지(해고일부터 3개월)"
    plan = make_plan("dismissal", facts, today="2027-01-17")
    assert not any("지났" in line for line in plan.diagnosis)
    assert plan.steps[0].deadline.startswith("2027-01-18까지")
    assert "구제신청" in plan.steps[0].text


def test_a_deadline_just_passed_may_have_ended_on_a_holiday():
    facts = {"workplace_size": "5명 이상", "start_date": "2024-03-04", "dismissal_date": "2026-10-16"}
    plan = make_plan("dismissal", facts, today="2027-01-20")
    assert any("지났을 수 있습니다" in line and "민법 제161조" in line for line in plan.diagnosis)
    assert "구제신청" in plan.steps[0].text and "해고무효확인" in plan.steps[1].text
    plan = make_plan("dismissal", facts, today="2027-01-26")
    assert any("이미 지났습니다" in line for line in plan.diagnosis)
