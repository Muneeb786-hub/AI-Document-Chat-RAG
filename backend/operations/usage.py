"""Show recorded provider spending. Safe while the application runs; changes nothing."""
import argparse
import sqlite3
import time
from pathlib import Path

from app.core.spending import FILE_NAME, NANO, month_of


def summary(vectors, month):
    path = Path(vectors).resolve() / FILE_NAME
    if not path.is_file():
        return []
    db = sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True, timeout=10)
    try:
        return db.execute("""SELECT COALESCE(workspace_id,'(no workspace)'),model,COUNT(*),SUM(reported=0),
            COALESCE(SUM(input_tokens),0),COALESCE(SUM(output_tokens),0),SUM(cost) FROM provider_calls
            WHERE month=? GROUP BY workspace_id,model ORDER BY SUM(cost) DESC""", (month,)).fetchall()
    finally:
        db.close()


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vectors', required=True, type=Path)
    parser.add_argument('--month', default=month_of(time.time()), help='UTC month, such as 2027-01')
    args = parser.parse_args(arguments)
    rows = summary(args.vectors, args.month)
    print('workspace\tmodel\tcalls\twithout_report\tinput_tokens\toutput_tokens\testimated_usd')
    for *values, cost in rows:
        print(*values, f'{cost / NANO:.6f}', sep='\t')
    print(f'Total for {args.month}: ${sum(row[-1] for row in rows) / NANO:.6f} (estimate; the provider invoice is final)')


if __name__ == '__main__':
    main()
