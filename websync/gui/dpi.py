"""Windows 고배율(HiDPI) 인식."""

from __future__ import annotations

import sys


def enable_dpi_awareness() -> bool:
    """프로세스를 per-monitor DPI 인식으로 바꾼다. 첫 Tk 창을 만들기 전에 호출해야 한다.

    customtkinter는 Tk를 초기화한 다음에 켠다. 그러면 Tk는 96 DPI와 축소된 화면 크기를
    기억해, 표·메뉴·툴팁 글자가 작아지고 창 크기 계산도 어긋난다.
    """
    if sys.platform != "win32":
        return False
    import ctypes

    try:
        # 이미 설정돼 있으면 E_ACCESSDENIED를 반환하며 기존 값이 유지된다.
        return ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0
    except (AttributeError, OSError):
        return False
