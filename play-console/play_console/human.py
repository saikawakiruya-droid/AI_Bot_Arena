"""人間ボット: 人間の入力をボットのインターフェース(decide)に載せ、エンジンのフックで結果とイベントを受け取る。

エンジンの run_match からは他のボットと同じく decide(observation) -> action で呼ばれる(10.1)。
ヘルプ・状態表示・解釈できない入力・引数入力の取り消しは decide 内のループで処理し、判断を消費しない。
"""
from .commands import ArgRequest, Meta, ParseError, build_menu, fill_arg, parse_line
from .inputs import InputContext, InputEnded
from .messages import describe_result, help_text, summarize_events
from .render import render_turn

MENU_PROMPT = "> 番号かコマンドを入力: "
META_LINE = "  help=ヘルプ status=再表示 quit=投了"
CONFIRM_PROMPT = "投了しますか? (y/n)> "
WAIT = {"action": "wait"}


class HumanBot:
    def __init__(self, game, cat, me, inp, screen):
        self.game = game            # GameSpec
        self.cat = cat              # エンジンのカタログ
        self.me = me                # 人間の陣営(0 / 1)
        self.inp = inp              # InputSource
        self.screen = screen        # Screen
        self.pending_events = []    # 次の判断で要約表示するイベント
        self.delivered = 0          # エンジンから受け取ったイベントの総数
        self.last_obs = None
        self.stopped = False        # 投了済み(エンジンは stop_requested を見て行動を処理しない)

    # --- エンジンのフック ---
    def on_events(self, events):
        """前回の通知以降のイベント。次の decide で要約して表示する。"""
        self.pending_events.extend(events)
        self.delivered += len(events)

    def on_action_result(self, result):
        """自分の行動の結果を直ちに表示する。この行動のイベントは結果の文で伝えるので要約には回さない。"""
        self.delivered += len(result.get("events") or ())
        self.screen.line(describe_result(self.game.name, result, self.last_obs, self.cat))

    def stop_requested(self):
        """投了(または対話入力の終端)のあと真。"""
        return self.stopped

    def undelivered(self, events):
        """エンジンのイベント列のうち、まだ受け取っていない末尾(試合後の要約用)。"""
        return events[self.delivered:]

    # --- ボットのインターフェース ---
    def decide(self, obs):
        """要約・盤面・状態・操作一覧を表示し、行動が確定するまで入力を読む。"""
        self.last_obs = obs
        name = self.game.name
        self.screen.line("[前回からの出来事]")
        for text in summarize_events(name, self.pending_events, self.me):
            self.screen.line("  " + text)
        self.pending_events = []
        menu = build_menu(name, obs, self.cat)
        self._show_turn(obs, menu)
        try:
            return self._read_action(obs, menu)
        except InputEnded:
            self.screen.line("入力が終わったため、投了として試合を打ち切ります。")
            return self._resign()

    def _read_action(self, obs, menu):
        """行動が確定するまで読む。投了が確定したら待機を返す。入力の終端は InputEnded のまま上げる。"""
        name = self.game.name
        while True:
            line = self.inp.read(MENU_PROMPT, InputContext(name, obs, "menu"), self.screen)
            try:
                parsed = parse_line(name, line, menu, obs, self.cat)
                while isinstance(parsed, ArgRequest):
                    arg = self.inp.read(f"{parsed.prompt}> ", InputContext(name, obs, "arg"), self.screen)
                    parsed = fill_arg(parsed, arg, obs, self.cat)
            except ParseError as e:
                self.screen.line(f"入力エラー: {e}")
                continue
            if parsed is Meta.HELP:
                self.screen.line(help_text(name, self.cat, obs))
            elif parsed is Meta.STATUS:
                self._show_turn(obs, menu)
            elif parsed is Meta.QUIT:
                answer = self.inp.read(CONFIRM_PROMPT, InputContext(name, obs, "confirm"), self.screen)
                if answer.strip().lower() == "y":
                    self.screen.line("投了します。")
                    return self._resign()
                self.screen.line("投了を取り消しました。")
            else:
                return parsed

    def _resign(self):
        self.stopped = True
        return dict(WAIT)

    def _show_turn(self, obs, menu):
        self.screen.line(render_turn(self.game.name, obs, self.cat, self.me))
        self.screen.line("[操作]")
        for item in menu:
            self.screen.line(f"  {item.number}) {item.label}  {item.command}")
        self.screen.line(META_LINE)
