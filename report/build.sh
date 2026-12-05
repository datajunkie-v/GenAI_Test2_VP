#!/bin/sh
# Builds report/report.pdf from report/report.md (pandoc -> HTML -> headless Chromium).
cd "$(dirname "$0")"
pandoc report.md -s --css style.css --embed-resources --metadata pagetitle="Report" -o report.html
node -e "
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + process.cwd() + '/report.html');
  await p.pdf({ path: 'report.pdf', format: 'A4', margin: { top: '14mm', bottom: '14mm', left: '15mm', right: '15mm' } });
  await b.close();
})();"
