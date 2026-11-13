class TestDutyRouting:
    """值班规则路由（spec: reply-timeout-duty-rule）：绑定外对象提醒 / 到点判定 / once / 关键词。"""

    def _duty_setup(self, responders_wx={"staff_a"}, reminded_wx=None):
        responders = {
            "wr_t": ResponderResolution(
                responder_wx_user_ids=set(responders_wx),
                mode="exclusive",
                responder_staff_ids={1},
            )
        }
        repo_cls = MagicMock()
        repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
        recorder = PushRecorder()
        marks = MagicMock()
        marks.mark_person_reminded = AsyncMock()
        marks.mark_all_reminded = AsyncMock()
        turn = TimedOutTurn(
            roomid="wr_t",
            first_at=NOW_MS - 11 * 60 * 1000,
            excerpt="订单呢？",
            room_name="客户群A",
            reminded_wx=reminded_wx or [],
        )
        return repo_cls, recorder, marks, turn

    async def test_duty_notifies_unbound_targets(self, db_session) -> None:
        """值班对象未绑定该群仍收提醒：聚合一条含规则名, 事件落库, 值班对象按人标记。"""
        from app.services.reply_timeout_remind import route_and_push_v2

        repo_cls, recorder, marks, turn = self._duty_setup()
        rules = [
            {
                "type": "duty",
                "name": "夜间值班",
                "threshold_seconds": 600,
                "notify_wx_ids": ["duty_a", "duty_b"],
            }
        ]
        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            summary = await route_and_push_v2(
                db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks
            )

        pushed = sorted(to[0][0] for to in recorder.calls)
        assert pushed == [
            "duty_a",
            "duty_b",
            "staff_a",
        ]  # 绑定人 + 两个值班对象各自一条
        duty_push = next(c for c in recorder.calls if c[0] == ["duty_a"])
        assert "夜间值班" in duty_push[1]
        assert summary["reminded"] == 3 and summary["events_created"] == 3
        marked = {c.args[1] for c in marks.mark_person_reminded.await_args_list}
        assert marked == {"staff_a", "duty_a", "duty_b"}
        marks.mark_all_reminded.assert_awaited_once()  # 全员（含值班）提醒完

    async def test_duty_not_due_keeps_turn(self, db_session) -> None:
        """值班档未到点：绑定人提醒, 值班对象不提醒, 回合保留（不置全员完）。"""
        from app.services.reply_timeout_remind import route_and_push_v2

        repo_cls, recorder, marks, turn = self._duty_setup()
        rules = [
            {
                "type": "duty",
                "name": "夜间值班",
                "threshold_seconds": 1200,
                "notify_wx_ids": ["duty_a"],
            }
        ]
        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            await route_and_push_v2(
                db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks
            )

        assert sorted(to[0][0] for to in recorder.calls) == ["staff_a"]
        marks.mark_all_reminded.assert_not_awaited()

    async def test_duty_once_per_turn(self, db_session) -> None:
        """值班对象本回合已提醒（ru 标记）不再重复。"""
        from app.services.reply_timeout_remind import route_and_push_v2

        repo_cls, recorder, marks, turn = self._duty_setup(
            reminded_wx=["staff_a", "duty_a"]
        )
        rules = [
            {
                "type": "duty",
                "name": "夜间值班",
                "threshold_seconds": 600,
                "notify_wx_ids": ["duty_a"],
            }
        ]
        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            summary = await route_and_push_v2(
                db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks
            )

        assert summary["reminded"] == 0 and recorder.calls == []
        marks.mark_all_reminded.assert_awaited_once()

    async def test_duty_room_keyword_filters(self, db_session) -> None:
        """值班规则群名关键词不命中：不提醒值班对象。"""
        from app.services.reply_timeout_remind import route_and_push_v2

        repo_cls, recorder, marks, turn = self._duty_setup()
        rules = [
            {
                "type": "duty",
                "name": "VIP值班",
                "threshold_seconds": 600,
                "room_keyword": "VIP",
                "notify_wx_ids": ["duty_a"],
            }
        ]
        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            await route_and_push_v2(
                db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks
            )

        assert sorted(to[0][0] for to in recorder.calls) == [
            "staff_a"
        ]  # 值班对象被关键词排除
        marks.mark_all_reminded.assert_awaited_once()
