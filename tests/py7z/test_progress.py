"""
Copyright (c) Modding Forge
"""

import datetime

import pytest

from py7z.progress import ProgressInfo


class TestProgressInfo:
    """
    Tests `py7z.progress.ProgressInfo`.
    """

    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (0, "00:00:00"),
            (59.9, "00:00:59"),
            (102, "00:01:42"),
            (3661, "01:01:01"),
            (360_000, "100:00:00"),
        ],
    )
    def test_durations(self, seconds: float, expected: str) -> None:
        """
        Tests the formatted durations.
        """

        # given
        info = ProgressInfo(elapsed_seconds=seconds, remaining_seconds=seconds)

        # then
        assert info.elapsed_formatted == expected
        assert info.eta_formatted == expected
        assert info.elapsed == info.remaining == datetime.timedelta(seconds=seconds)

    def test_unknown_remaining_time(self) -> None:
        """
        Tests the values while the remaining time is unknown.
        """

        # given
        info = ProgressInfo()

        # then
        assert info.eta_formatted == "--:--:--"
        assert info.remaining is None
        assert "rem" not in info.summary

    @pytest.mark.parametrize(
        ("speed", "expected"),
        [
            (0, "0 B/s"),
            (1023, "1023 B/s"),
            (1536, "1.5 KB/s"),
            (12.3 * 1024**2, "12.3 MB/s"),
            (2048 * 1024**3, "2048.0 GB/s"),
        ],
    )
    def test_speed_human(self, speed: float, expected: str) -> None:
        """
        Tests that the speed has a suitable unit.
        """

        # when / then
        assert ProgressInfo(speed_bytes_per_sec=speed).speed_human == expected

    def test_summary(self) -> None:
        """
        Tests that the summary contains all relevant values.
        """

        # given
        info = ProgressInfo(
            percent=42.34,
            speed_bytes_per_sec=9.5 * 1024**2,
            elapsed_seconds=5,
            remaining_seconds=2,
            completed_files=3,
            total_files=5,
            current_file="src/foo.py",
        )

        # then
        assert info.summary == (
            " 42.3%  9.5 MB/s  elapsed 00:00:05  rem 00:00:02  [3/5 files]  'src/foo.py'"
        )
