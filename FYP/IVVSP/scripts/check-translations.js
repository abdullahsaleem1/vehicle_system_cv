/**
 * Compare the sentences in the app with i18n/ur.json:  node scripts/check-translations.js
 *
 * A sentence is text between tags, a value given to t(), or a string in a place that ends up on the screen (a label, a
 * title, a returned message). Strings with a space in them count everywhere, except in the list of exceptions below.
 */
const fs = require('fs');
const path = require('path');
const { parse } = require('@babel/parser');
const traverse = require('@babel/traverse').default;

const ROOT = path.join(__dirname, '..');
const SHOWN = new Set(['title', 'label', 'body', 'message', 'hint', 'helperText', 'placeholder', 'subtitle', 'description', 'actionLabel', 'cta',
  'requirement', 'headline', 'statusText', 'footnote', 'action', 'text', 'accessibilityLabel', 'accessibilityHint', 'value', 'periodLabel', 'area']);
const HIDDEN = new Set(['style', 'testID', 'icon', 'source', 'key', 'mode', 'Content-Type', 'photosPermission']);
// Plates and numbers, names that stay as they are, and sentences that go to staff in English
const EXCEPTIONS = [/^[^a-z]*$/, /^(IVVSP|CNIC)$|^rgba|^Dev only/, /^No refresh token|^Refresh response|^No GPS:|^The citizen asked/, /^[a-z]+([A-Z][a-z]+)+$/];

function* files(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) yield* files(path.join(dir, entry.name));
    else if (/\.jsx?$/.test(entry.name)) yield path.join(dir, entry.name);
  }
}

const found = new Map();
for (const dir of ['app', 'components', 'constants', 'hooks', 'services', 'store', 'utils']) {
  for (const file of files(path.join(ROOT, dir))) {
    const add = (node, text) => text.split('|').length > 1 && !text.includes(' | ') ? text.split('|').forEach((s) => add(node, s)) : keep(node, text);
    const keep = (node, text) => {
      const sentence = text.replace(/\s*\n\s*/g, (gap) => (text.includes('&\n') ? gap : ' ')).trim();
      if (/[A-Za-z]{2}/.test(sentence) && !EXCEPTIONS.some((e) => e.test(sentence))) found.set(sentence, `${path.relative(ROOT, file)}:${node.loc.start.line}`);
    };
    traverse(parse(fs.readFileSync(file, 'utf8'), { sourceType: 'module', plugins: ['jsx'] }), {
      JSXText: ({ node }) => add(node, node.value),
      StringLiteral(p) {
        const owner = p.findParent((q) => q.isObjectProperty() || q.isJSXAttribute() || q.isCallExpression() || q.isReturnStatement() || q.isImportDeclaration());
        const name = owner?.isObjectProperty() ? owner.node.key.name ?? owner.node.key.value : owner?.isJSXAttribute() ? owner.node.name.name : null;
        const call = owner?.isCallExpression() ? owner.node.callee.name ?? owner.node.callee.object?.name : null;
        if (owner?.isImportDeclaration() || HIDDEN.has(name) || call === 'console' || (owner?.isObjectProperty() && p.key === 'key' && !p.node.value.includes(' '))) return;
        const shown = call === 't' || (/^[A-Z]/.test(p.node.value) && (SHOWN.has(name) || owner?.isReturnStatement() || p.parentPath.isArrayExpression()));
        if (shown || p.node.value.trim().includes(' ')) add(p.node, p.node.value);
      },
    });
  }
}

const ur = require('../i18n/ur.json');
const missing = [...found].filter(([sentence]) => !(sentence in ur));
const unused = Object.keys(ur).filter((sentence) => !found.has(sentence) && !EXCEPTIONS.some((e) => e.test(sentence)));
const values = (s) => (s.match(/\{\w+\}/g) ?? []).sort().join();
const wrong = [ur, require('../i18n/ur-server.json')].flatMap((list) => Object.entries(list).filter(([en, text]) => values(en) !== values(text)));

if (process.argv.includes('--list')) console.log(JSON.stringify(missing.map(([s]) => s), null, 0));
else {
  missing.forEach(([s, where]) => console.log(`no Urdu   ${where}  ${s}`));
  wrong.forEach(([s]) => console.log(`values differ  ${s}`));
  unused.forEach((s) => console.log(`not used  ${s}`));
  console.log(`${found.size} sentences, ${missing.length} without Urdu, ${unused.length} not used`);
}
process.exitCode = missing.length || wrong.length ? 1 : 0;
