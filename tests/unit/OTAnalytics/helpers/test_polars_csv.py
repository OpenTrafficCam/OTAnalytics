from pathlib import Path

import polars as pl

from OTAnalytics.helpers.polars_csv import write_csv


class TestWriteCsv:
    def test_replace_writes_header(self, tmp_path: Path) -> None:
        output = tmp_path / "out.csv"
        output.write_text("old content\n")

        write_csv(pl.DataFrame({"a": [1]}), output, append=False)

        assert output.read_text() == "a\n1\n"

    def test_append_adds_rows_without_header(self, tmp_path: Path) -> None:
        output = tmp_path / "out.csv"
        write_csv(pl.DataFrame({"a": [1]}), output, append=False)

        write_csv(pl.DataFrame({"a": [2]}), output, append=True)

        assert output.read_text() == "a\n1\n2\n"
