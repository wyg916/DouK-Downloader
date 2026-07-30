from rich.console import Console
from rich.text import Text

from src.custom import (
    PROMPT,
    GENERAL,
    INFO,
    WARNING,
    ERROR,
    DEBUG,
)

__all__ = ["ColorfulConsole", "GuiConsole"]


class ColorfulConsole(Console):
    def __init__(self, *args, debug: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.debug_mode = debug

    def print(self, *args, style=GENERAL, highlight=False, **kwargs):
        super().print(*args, style=style, highlight=highlight, **kwargs)

    def info(self, *args, highlight=False, **kwargs):
        self.print(*args, style=INFO, highlight=highlight, **kwargs)

    def warning(self, *args, highlight=False, **kwargs):
        self.print(*args, style=WARNING, highlight=highlight, **kwargs)

    def error(self, *args, highlight=False, **kwargs):
        self.print(*args, style=ERROR, highlight=highlight, **kwargs)

    def debug(self, *args, highlight=False, **kwargs):
        if self.debug_mode:
            self.print(*args, style=DEBUG, highlight=highlight, **kwargs)

    def input(self, prompt="", style=PROMPT, *args, **kwargs):
        try:
            return super().input(Text(prompt, style=style), *args, **kwargs)
        except EOFError as e:
            raise KeyboardInterrupt from e


class GuiConsole(ColorfulConsole):
    """用于 GUI 场景的 Console，将输出同步到界面日志."""

    def __init__(self, *args, gui_log=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.gui_log = gui_log

    def print(self, *args, style=GENERAL, highlight=False, **kwargs):
        # 先将纯文本同步到 GUI 日志（如果提供了回调）
        if self.gui_log is not None:
            try:
                parts = []
                for value in args:
                    # Rich 会用 NewLine 渲染空行，直接 str() 会泄露对象 repr。
                    if value.__class__.__name__ == "NewLine":
                        continue
                    parts.append(value.plain if isinstance(value, Text) else str(value))
                message = " ".join(parts)
                if message:
                    self.gui_log(message)
            except Exception:
                # 日志同步失败不影响原有控制台输出
                pass
        # 再走原有的彩色控制台逻辑
        super().print(*args, style=style, highlight=highlight, **kwargs)
