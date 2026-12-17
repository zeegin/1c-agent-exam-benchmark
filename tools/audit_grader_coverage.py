"""Report catalogue disagreements without changing scores."""
import argparse
from collections import Counter
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / 'rules/1c-specialist-platform/rules.json'
TICKET = ROOT / 'tasks/1c-platform-official-sample/checks.json'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def audit(book, ticket):
    """The ticket describes a target; readiness describes the currently implemented subset."""
    book_ids = Counter(r['id'] for r in book['rules'])
    ticket_ids = Counter(r['rule_id'] for r in ticket['official_rules'])
    duplicates = {k for counts in (book_ids, ticket_ids) for k,n in counts.items() if n > 1}
    if duplicates or book_ids != ticket_ids:
        raise ValueError(f'Rule IDs: duplicate {sorted(duplicates)}, missing from ticket {sorted(book_ids.keys()-ticket_ids.keys())}, missing from catalogue {sorted(ticket_ids.keys()-book_ids.keys())}')
    rules = {r['id']: r for r in book['rules']}
    discrepancies = []
    for item in ticket['official_rules']:
        rule = rules[item['rule_id']]
        check = rule['stand_check']
        if item['coverage'] == 'not_implemented' and check['readiness'] in ('ready', 'partial'):
            discrepancies.append({'id': item['rule_id'], 'applicability': item['applicability'],
                                  'target_coverage': item['coverage'], 'current_readiness': check['readiness'],
                                  'implemented_description': check['how'], 'target_description': item['ticket_check']})
    requirements = [dict(id=r['id'], title=r['title'], reason=r['stand']['how'])
                    for r in ticket['requirements'] if r['stand']['status'] != 'checked']
    return {'schema_version': 1, 'discrepancies': discrepancies, 'partial_requirements': requirements}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='write JSON here; otherwise print to stdout')
    args = parser.parse_args()
    result = audit(read(BOOK), read(TICKET))
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
