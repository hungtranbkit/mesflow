#!/usr/bin/env python3
"""Embed shared FAQ assets so the landing answers even when support is down.

Also generates the standalone-app copies (static/support-assistant.js +
templates/support_knowledge.html) so deployments without the apex nginx +
isolated public-support service (ProdTest, Kiosk) still serve
/support/assistant.js and /support/knowledge from the main app instead of
404ing the /app widget script.
"""
import html
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
SERVICE=ROOT/'services/public-support'
facts=json.loads((SERVICE/'public-facts.json').read_text())
public=[{k:f[k] for k in ('id','label','text','keys','href')} for f in facts]
script=(SERVICE/'assistant.js').read_text().replace('/*PUBLIC_FACTS*/[]',json.dumps(public,ensure_ascii=False))
widget=(SERVICE/'widget.js').read_text()
p=ROOT/'app/mesflow/web/templates/welcome.html';text=p.read_text()
start=text.index('<!-- PUBLIC SUPPORT GENERATED -->');end=text.index('<!-- /PUBLIC SUPPORT GENERATED -->')
updated=text[:start]+'<!-- PUBLIC SUPPORT GENERATED -->\n<script>\n'+script+'\n'+widget+'\n</script>\n'+text[end:]
if '--check' in sys.argv:
 if updated!=text:raise SystemExit('Run scripts/sync-public-support.py')
else:p.write_text(updated)

# The authenticated shell uses the same controller, without duplicating the KB.
app_widget=ROOT/'app/mesflow/web/static/support-widget.js'
if '--check' in sys.argv:
 if app_widget.read_text()!=widget:raise SystemExit('Run scripts/sync-public-support.py')
else:app_widget.write_text(widget)

# Standalone deployments (ProdTest/Kiosk) have no apex nginx proxying to the
# isolated public-support service, so the main app serves the same generated
# assistant script and knowledge page itself. Public facts only, no secrets.
app_assistant=ROOT/'app/mesflow/web/static/support-assistant.js'
sections=''.join(f'<section id="{f["id"]}"><h2>{html.escape(f["label"])}</h2><p>{html.escape(f["text"])}</p><a href="{html.escape(f["href"] if not f["href"].startswith("#") else "/welcome"+f["href"])}">Mở chức năng / minh họa</a></section>' for f in facts)
knowledge=('<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Thông tin sản phẩm MESFlow</title><style>body{font:18px/1.6 system-ui;max-width:780px;margin:auto;padding:20px;color:#173039}section{padding:12px 0;border-bottom:1px solid #ddd}a{color:#006653}</style><a href="/">MESFlow</a><h1>Thông tin sản phẩm công khai</h1><p>Nguồn trả lời của trợ lý. Không chứa dữ liệu xưởng; chức năng thực tế phụ thuộc cấu hình và quyền tài khoản.</p>'+sections+'</html>\n')
app_knowledge=ROOT/'app/mesflow/web/templates/support_knowledge.html'
if '--check' in sys.argv:
 if not app_assistant.exists() or app_assistant.read_text()!=script:raise SystemExit('Run scripts/sync-public-support.py')
 if not app_knowledge.exists() or app_knowledge.read_text()!=knowledge:raise SystemExit('Run scripts/sync-public-support.py')
else:
 app_assistant.write_text(script);app_knowledge.write_text(knowledge)
