from datetime import date, datetime, timedelta


def parse_iso_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def generate_schedule_plan(
    topics,
    start_date_str: str,
    end_date_str: str,
    daily_study_minutes: int = 180,
    weekly_study_days=None,
    weekly_test_day: int = 6,
    include_daily_revision: bool = True,
    include_weekly_test: bool = True,
):
    """
    Distribute all study topics across [start_date, end_date] without silently omitting any topic.
    Returns (tasks_list, warnings_list, summary_dict).
    """
    if weekly_study_days is None:
        weekly_study_days = {0, 1, 2, 3, 4, 5}
    else:
        weekly_study_days = {int(d) for d in weekly_study_days}

    start_d = parse_iso_date(start_date_str)
    end_d = parse_iso_date(end_date_str)
    if end_d < start_d:
        raise ValueError("End date must be on or after start date.")

    all_days = []
    cur = start_d
    while cur <= end_d:
        all_days.append(cur)
        cur += timedelta(days=1)

    study_days = [d for d in all_days if d.weekday() in weekly_study_days]
    if not study_days:
        study_days = list(all_days)

    warnings = []

    # Reserve final days for full syllabus revision & final mock tests when duration allows
    final_review_days = []
    if len(study_days) >= 14:
        reserve_count = max(2, min(5, len(study_days) // 12))
        final_review_days = study_days[-reserve_count:]
        core_days = study_days[:-reserve_count]
    elif len(study_days) >= 5:
        final_review_days = [study_days[-1]]
        core_days = study_days[:-1]
    else:
        core_days = list(study_days)

    # Order topics by priority (high -> medium -> low) while keeping subject/display order
    priority_rank = {"high": 0, "medium": 1, "low": 2}
    ordered_topics = sorted(
        topics,
        key=lambda t: (
            priority_rank.get((t.get("priority") or "medium").lower(), 1),
            t.get("subject_order", 0),
            t.get("display_order", 0),
            t.get("id", 0),
        ),
    )

    revision_reserve = 15 if (include_daily_revision and daily_study_minutes >= 60) else 0
    core_daily_capacity = max(30, daily_study_minutes - revision_reserve)

    total_topic_minutes = sum(max(15, int(t.get("estimated_minutes") or 60)) for t in ordered_topics)
    total_core_capacity = len(core_days) * core_daily_capacity

    if total_topic_minutes > total_core_capacity:
        warnings.append(
            f"Syllabus requires {total_topic_minutes} mins (~{round(total_topic_minutes / 60, 1)} hrs), "
            f"which exceeds the {total_core_capacity} mins capacity across {len(core_days)} study days. "
            "All topics are still scheduled within your end date—consider increasing daily hours or extending the end date."
        )

    tasks = []
    if ordered_topics and core_days:
        # Distribute topics across core_days without exceeding end_date and without dropping any topic
        day_minutes = {d: 0 for d in core_days}
        day_idx = 0

        for topic in ordered_topics:
            est = max(15, int(topic.get("estimated_minutes") or 60))
            # Advance to next day if current day already has >= capacity and more days remain
            while (
                day_idx < len(core_days) - 1
                and day_minutes[core_days[day_idx]] > 0
                and day_minutes[core_days[day_idx]] + est > core_daily_capacity
            ):
                day_idx += 1

            assigned_day = core_days[day_idx]
            day_minutes[assigned_day] += est
            tasks.append(
                {
                    "topic_id": topic["id"],
                    "task_type": "study",
                    "title": topic["topic_name"],
                    "description": topic.get("subtopics") or topic.get("description") or "",
                    "scheduled_date": assigned_day.isoformat(),
                    "planned_minutes": est,
                    "status": "pending",
                }
            )

            # Avoid assigning an unrealistic number of topics per day when capacity is ample
            if day_idx < len(core_days) - 1 and day_minutes[assigned_day] >= core_daily_capacity:
                day_idx += 1

        # Daily revision slots on active study days
        if include_daily_revision:
            active_dates = sorted({t["scheduled_date"] for t in tasks})
            for d_str in active_dates:
                tasks.append(
                    {
                        "topic_id": None,
                        "task_type": "revision",
                        "title": "Daily Revision & Recall",
                        "description": "Review today's concepts, key formulas, and short notes.",
                        "scheduled_date": d_str,
                        "planned_minutes": 15,
                        "status": "pending",
                    }
                )

    # Weekly tests & backlog catch-up sessions
    if include_weekly_test and weekly_test_day is not None:
        week_num = 1
        for d in all_days:
            if d.weekday() == int(weekly_test_day):
                tasks.append(
                    {
                        "topic_id": None,
                        "task_type": "test",
                        "title": f"Week {week_num} Revision & Weekly Test",
                        "description": "Weekly self-assessment test and backlog catch-up session.",
                        "scheduled_date": d.isoformat(),
                        "planned_minutes": min(120, daily_study_minutes),
                        "status": "pending",
                    }
                )
                week_num += 1

    # Final full syllabus revision & mock test days
    for idx, d in enumerate(final_review_days, start=1):
        tasks.append(
            {
                "topic_id": None,
                "task_type": "mock_test" if idx == len(final_review_days) else "revision",
                "title": (
                    "Final Full-Syllabus Mock Test"
                    if idx == len(final_review_days)
                    else f"Full Syllabus Revision Day {idx}"
                ),
                "description": "Complete syllabus revision and exam-speed practice.",
                "scheduled_date": d.isoformat(),
                "planned_minutes": daily_study_minutes,
                "status": "pending",
            }
        )

    summary = {
        "total_topics": len(ordered_topics),
        "total_tasks": len(tasks),
        "study_days": len(study_days),
        "total_topic_minutes": total_topic_minutes,
        "total_capacity_minutes": total_core_capacity,
    }
    return tasks, warnings, summary
