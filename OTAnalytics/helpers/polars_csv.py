from pathlib import Path

import polars as pl


def write_csv(dataframe: pl.DataFrame, output_path: Path, append: bool) -> None:
    """Write the dataframe as CSV.

    Args:
        dataframe (pl.DataFrame): the rows to write.
        output_path (Path): the CSV file.
        append (bool): whether to append the rows without header to an existing
            file instead of replacing it.
    """
    with open(output_path, "ab" if append else "wb") as file:
        dataframe.write_csv(file, include_header=not append)
