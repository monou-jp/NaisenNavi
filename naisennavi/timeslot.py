# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""時間帯（日中・夜間・休日）と当番日の判定。基準は設定・休日マスタで管理する。"""
import datetime

from . import settings
from .models import DutyAssignment, DutyType, Holiday
from .util import now, parse_time


def holiday_of(d):
    h = Holiday.get_or_none(Holiday.date == d)
    return h.name if h else None


def is_closed_day(d):
    if d.weekday() == 6:
        return True, "日曜"
    if holiday_of(d):
        return True, holiday_of(d)
    if d.weekday() == 5 and settings.get("saturday_mode") == "closed":
        return True, "土曜"
    return False, ""


def current_slot(at=None):
    """('day'|'night'|'holiday', 表示ラベル)"""
    at = at or now()
    d, t = at.date(), at.time()
    closed, why = is_closed_day(d)
    if closed:
        return "holiday", f"休日（{why}）"
    start = parse_time(settings.get("weekday_start"), datetime.time(8, 30))
    end = parse_time(settings.get("weekday_end"), datetime.time(17, 15))
    if d.weekday() == 5 and settings.get("saturday_mode") == "half":
        end = parse_time(settings.get("saturday_end"), datetime.time(12, 30))
        if t >= end:
            return "holiday", "土曜午後（休日扱い）"
    if start <= t < end:
        return "day", "日中（診療時間内）"
    return "night", "夜間"


def duty_date(at=None):
    """当直表の『今日』。切替時刻より前は前日の当番を表示する"""
    at = at or now()
    switch = parse_time(settings.get("duty_switch_time"), datetime.time(8, 30))
    if at.time() < switch:
        return at.date() - datetime.timedelta(days=1)
    return at.date()


def todays_duty(d=None, can_see=lambda n: True):
    d = d or duty_date()
    out = []
    types = DutyType.select().where(DutyType.active == True).order_by(  # noqa: E712
        DutyType.sort_order, DutyType.id)
    for t in types:
        if not can_see({"visibility": t.visibility}):
            continue
        assigns = list(DutyAssignment.select()
                       .where(DutyAssignment.duty_type == t, DutyAssignment.date == d)
                       .order_by(DutyAssignment.id))
        out.append({"type": t, "assignments": assigns})
    return out
