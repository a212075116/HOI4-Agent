"""Strict complete own-unit ordinary-order quotation; no native calls or policy."""
import re

def validate_order_quote(quote,snapshot,unit,origin=None):
    context=quote.get('context') if isinstance(quote,dict) else None
    if (not isinstance(quote,dict) or quote.get('available')is not True or quote.get('complete')is not True or
        type(quote.get('capability_catalog_version'))is not int or quote.get('capability_catalog_version')!=1 or quote.get('unit')!=unit or
        not isinstance(unit,str) or not re.fullmatch('[0-9a-f]{16}',unit) or not int(unit,16) or
        not isinstance(context,dict) or any(context.get(k)!=snapshot.get(k)for k in ('session','world','action_revision'))):
        raise ValueError('ORDER_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT')
    source=quote.get('from');rows=quote.get('options')
    if (type(source)is not int or not 1<=source<=100000 or origin is not None and source!=origin or
        not isinstance(rows,list) or len(rows)>128):raise ValueError('ORDER_OPTIONS_INVALID_ORIGIN_OR_ROWS')
    seen=set()
    for row in rows:
        if (not isinstance(row,dict) or row.get('unit')!=unit or row.get('from')!=source or
            type(row.get('target'))is not int or not 1<=row['target']<=100000 or row['target']in seen or
            type(row.get('legal_move'))is not bool or type(row.get('legal_attack'))is not bool):
            raise ValueError('ORDER_OPTIONS_INVALID_ROW')
        seen.add(row['target'])
    return rows
