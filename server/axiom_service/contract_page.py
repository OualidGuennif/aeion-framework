"""The HTTP contract as one page for people: every operation of api/openapi.json, with no script and no other address."""
import html

STYLE = ('body{font:15px/1.5 system-ui,sans-serif;max-width:70rem;margin:2rem auto;padding:0 1rem;color:#111;background:#fff}'
         'table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:.5rem;border-bottom:1px solid #ddd;vertical-align:top}'
         'code{background:#f3f4f6;padding:.1rem .3rem;border-radius:3px;overflow-wrap:anywhere}')


def render(contract):
    """HTML of a parsed OpenAPI document. A parameter is followed by * when it is required."""
    text = lambda value: html.escape(' '.join(str(value or '').split()))
    shared = contract.get('components', {}).get('parameters', {})
    rows = []
    for path, item in contract['paths'].items():
        for method in ('get', 'put', 'post', 'patch', 'delete'):
            if method not in item:
                continue
            operation = item[method]
            named = [shared.get(p['$ref'].rsplit('/', 1)[-1], {}) if '$ref' in p else p
                     for p in (*item.get('parameters', ()), *operation.get('parameters', ()))]
            cells = (f'<code>{method.upper()} {text(path)}</code>', text(operation.get('summary') or operation.get('description')),
                     ', '.join(f"<code>{text(p.get('name'))}{'*' if p.get('required') else ''}</code>" for p in named) or 'none',
                     ', '.join(map(text, operation.get('x-axiom-modes', ()))))
            rows.append('<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>')
    title = text(f"{contract['info']['title']} {contract['info']['version']}")
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{title}</title>'
            f'<style>{STYLE}</style><h1>{title}</h1><p>{text(contract["info"].get("description"))}</p>'
            f'<p>{len(rows)} operations. The full contract, for a program or an OpenAPI viewer: <a href="/v1/openapi.json">/v1/openapi.json</a>. '
            'Agents can also use MCP at <code>/mcp/</code>.</p><table><tr><th>Operation</th><th>Answers</th><th>Parameters (* required)</th>'
            f'<th>Service mode</th></tr>{"".join(rows)}</table></html>')
