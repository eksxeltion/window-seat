// Risk labeler matching rules.
//
// This is the single place that decides whether one changed file in a pull
// request should force the risk:red label. It is used by
// .github/workflows/risk-labeler.yml (loaded from the trusted base / default
// branch checkout, never from the PR head) and by tests/test_risk_labeler.py.
//
// Pure functions only: no network, no filesystem, no process access.
//
// Rules, in order, for each changed file (both filename and previous_filename):
//   1. Path rules (always applied, including under tests/):
//      vercel.json, anything under .github/, package.json, lockfiles, env files.
//   2. Keyword rules on paths, skipped when the path is under tests/ (the
//      same rules as for patches, see 4, but without exceptions).
//   3. Missing patch: the API omits "patch" for binaries and for diffs it
//      considers too large. A file outside tests/ that is not a known binary
//      (see BINARY_EXTENSIONS) and changed but has no patch forces red, so a
//      large rewrite of js/receiver.js cannot slip through unread. Binaries
//      (png, ico...) fall back to the path rules only.
//   4. Patch rules, skipped when every path of the file is under tests/. Only
//      added and removed lines are scanned (not context lines or hunk
//      headers). Text is split into identifiers ([A-Za-z0-9_$] runs) and each
//      identifier into camelCase / snake_case parts (identifierParts):
//      a. Part keywords: a part equal to payment(s), stripe or secret(s), or a
//         part starting with auth or oauth (createPaymentIntent, loadStripe,
//         JWT_SECRET, isAuthenticated, Authorization, authMiddleware, oauth).
//         The auth prefix does not match the author family (author, authors,
//         authored, authoring, authority); authorize and authorization still
//         match.
//      b. Whole-word keywords, only for the noisy words key, token (and
//         delete, see DELETE_MATCHES_PARTS): the whole identifier (or path
//         word) must equal the word, optionally plural. "fooToken", "monkey",
//         "keyframe", "keyFrame" and "tokenizer" do not match. In patches a
//         few observed uses of "key" and "delete" are allowed (see
//         wordIsHarmless): "key" as a plain word in a comment or in markdown,
//         named TV remote, UI cache key and Set calls. Everything else,
//         including any "token", stays red.
//      c. Trailing credential noun: an identifier whose last part is secret,
//         password or passwd (JWT_SECRET, myPassword, db_passwd).
//      d. Credential pair: a credential qualifier immediately followed by a
//         credential noun ("apiKey", "api_key", "access_token", "AUTH_TOKEN",
//         "supabaseKey", "sessionToken", "private_key"), also when glued or
//         split oddly ("apikey", "APIkey", "GitHubToken"; see credentialIn).
//         Generic names such as "fooToken", "playerToken" or "csrfToken" have
//         no qualifier and do not match.
//   Reasons name only fixed vocabulary (the keyword, the qualifier+noun pair),
//   never text copied from the patch, because they end up in workflow logs.

'use strict';

const KEYWORDS = ['auth', 'key', 'secret', 'token', 'payment', 'stripe', 'delete'];

// Pending a decision by Stephane: should "delete" also match identifier parts
// (deleteCam, onDelete)? Currently false: "delete" is a whole word only, like
// key and token. Flip to true to match it as an exact part instead.
const DELETE_MATCHES_PARTS = false;

// Matched against single identifier parts.
const PART_PREFIX_KEYWORDS = ['auth', 'oauth'];
// "author" and its inflections are not auth. "authorize" / "authorization" are.
const isAuthorWord = (part) =>
  part.startsWith('author') &&
  !part.startsWith('authorize') &&
  !part.startsWith('authorization');

const partPrefixHit = (part) => {
  for (const pre of PART_PREFIX_KEYWORDS) {
    if (!part.startsWith(pre)) continue;
    if (pre === 'auth' && isAuthorWord(part)) continue;
    return pre;
  }
  return null;
};
const PART_EXACT_KEYWORDS = new Map([
  ['payment', 'payment'],
  ['payments', 'payment'],
  ['stripe', 'stripe'],
  ['secret', 'secret'],
  ['secrets', 'secret'],
]);
if (DELETE_MATCHES_PARTS) {
  PART_EXACT_KEYWORDS.set('delete', 'delete');
  PART_EXACT_KEYWORDS.set('deletes', 'delete');
}

// Matched only against a whole identifier or path word (noisy as parts).
const WHOLE_WORD_KEYWORDS = DELETE_MATCHES_PARTS ? ['key', 'token'] : ['key', 'token', 'delete'];

// An identifier whose last part is one of these is red (JWT_SECRET, myPassword).
const TRAILING_CREDENTIAL_NOUNS = new Set(['secret', 'password', 'passwd']);

// Extensions of binary files. The API never has a patch for these, so a
// missing patch on them is expected and only the path rules apply. Any other
// file (text, unknown extension, or no extension) that changed but has no
// patch forces red.
const BINARY_EXTENSIONS = new Set([
  'avif', 'bin', 'bmp', 'dll', 'dylib', 'eot', 'exe', 'gif', 'gz', 'ico', 'jar',
  'jpeg', 'jpg', 'lockb', 'mov', 'mp3', 'mp4', 'ogg', 'otf', 'pdf', 'png', 'so',
  'tgz', 'tif', 'tiff', 'ttf', 'wasm', 'wav', 'webm', 'webp', 'woff', 'woff2', 'zip',
]);

const LOCKFILES = new Set([
  'package-lock.json',
  'yarn.lock',
  'pnpm-lock.yaml',
  'bun.lockb',
  'npm-shrinkwrap.json',
]);

// Words that, placed right before a credential noun, mark a credential.
const CREDENTIAL_QUALIFIERS = [
  'access',
  'admin',
  'api',
  'app',
  'auth',
  'aws',
  'bearer',
  'client',
  'deploy',
  'encryption',
  'gh',
  'github',
  'id',
  'master',
  'npm',
  'oauth',
  'personal',
  'private',
  'refresh',
  'secret',
  'service',
  'session',
  'signing',
  'stripe',
  'supabase',
  'vercel',
  'webhook',
];

const CREDENTIAL_NOUNS = [
  'credential',
  'credentials',
  'key',
  'keys',
  'passwd',
  'password',
  'pwd',
  'secret',
  'secrets',
  'token',
  'tokens',
];

// "apikey" -> "api+key". Values come only from the fixed lists above, so they
// are safe to log.
const GLUED = new Map();
for (const q of CREDENTIAL_QUALIFIERS) {
  for (const n of CREDENTIAL_NOUNS) {
    if (!GLUED.has(q + n)) GLUED.set(q + n, `${q}+${n}`);
  }
}
// Longest window of consecutive identifier parts joined when looking for a
// qualifier + noun pair ("GitHubToken" -> git, hub, token).
const MAX_WINDOW = 4;

const WHOLE_WORD_FORMS = new Map();
for (const k of WHOLE_WORD_KEYWORDS) {
  WHOLE_WORD_FORMS.set(k, k);
  WHOLE_WORD_FORMS.set(`${k}s`, k);
}

const TESTS_PREFIX = 'tests/';

// Escape untrusted text so it cannot inject workflow commands via logs.
const sanitizeLog = (text) =>
  String(text).replace(/%/g, '%25').replace(/\r/g, '%0D').replace(/\n/g, '%0A');

const basename = (p) => {
  const parts = String(p).split('/');
  return parts[parts.length - 1];
};

const isTestsPath = (p) => typeof p === 'string' && p.startsWith(TESTS_PREFIX);

// Split an identifier into lowercase parts on _, $, digits and camelCase
// boundaries: "apiKey" -> [api, key], "APIKey" -> [api, key],
// "AUTH_TOKEN" -> [auth, token], "fooToken" -> [foo, token].
const identifierParts = (ident) => {
  const parts = [];
  for (const chunk of String(ident).split(/[^A-Za-z]+/)) {
    if (!chunk) continue;
    const m = chunk.match(/[A-Z]+(?![a-z])|[A-Z]?[a-z]+/g);
    if (m) for (const p of m) parts.push(p.toLowerCase());
  }
  return parts;
};

// Returns the matched "qualifier+noun" pair if the identifier looks like a
// credential, else null. Any window of up to MAX_WINDOW consecutive parts is
// joined and compared with the glued pairs, so "apiKey" (api, key), "AUTH_TOKEN"
// (auth, token), "apikey" (apikey), "GitHubToken" (git, hub, token) and
// "APIkey" (ap, ikey) all match, while "fooToken" (footoken, token),
// "playerToken", "monkey" and "keyFrame" do not.
// The identifier itself is never returned: it may be a credential value
// copied from a string literal, and the reason ends up in workflow logs.
const credentialIn = (ident) => {
  const parts = identifierParts(ident);
  for (let i = 0; i < parts.length; i++) {
    let joined = '';
    for (let j = i; j < parts.length && j < i + MAX_WINDOW; j++) {
      joined += parts[j];
      const pair = GLUED.get(joined);
      if (pair) return pair;
    }
  }
  return null;
};

// In code, identifiers are runs of [A-Za-z0-9_$].
const CODE_WORDS = /[A-Za-z0-9_$]+/g;
// In paths, any non-alphanumeric character separates whole words.
const PATH_WORDS = /[A-Za-z0-9]+/g;

// Returns a fixed-vocabulary reason if one identifier matches a part rule.
const identifierHit = (ident) => {
  const parts = identifierParts(ident);
  for (const part of parts) {
    const k = PART_EXACT_KEYWORDS.get(part);
    if (k) return `keyword "${k}" in identifier part`;
    const prefix = partPrefixHit(part);
    if (prefix) return `keyword "${prefix}" in identifier part`;
  }
  if (parts.length > 0 && TRAILING_CREDENTIAL_NOUNS.has(parts[parts.length - 1])) {
    return `identifier ending in "${parts[parts.length - 1]}"`;
  }
  const pair = credentialIn(ident);
  if (pair) return `credential-like identifier (${pair})`;
  return null;
};

// --- Allowed uses of the whole words key and delete in patches. ---
// This is an allow-list of false positives seen in real pull requests. Anything
// it does not recognize stays red. "token" has no exceptions. When adding one,
// name the receiver or variable: "x.delete(id)" and "const key = ..." alone say
// nothing about whether data or a credential is involved.

const JS_PATH = /\.(?:[cm]?[jt]s|[jt]sx|html?)$/i;
const DOCS_PATH = /\.(?:md|markdown)$/i;
const CSS_PATH = /\.css$/i;
// Characters looked at on each side of a word; bounds the work on minified lines.
const CONTEXT = 200;

// Code uses. Each entry is [text before the word, text after it], both on the
// same line. "^" in the first one is the real start of the line.
const HARMLESS_KEY_CODE = [
  // Keyboard event reads: e.key, { key: e.key }. An assignment to e.key is not a read.
  [/(?:^|[^\w$.#])(?:e|ev|event)\.$/, /^(?!\s*=(?!=))(?!\s*:)/],
  [/[{,]\s*$/, /^: (?:e|ev|event)\.key\b/],
  // TV remote code in js/receiver.js (PR 77).
  [/(?:^|[^\w$.#])$/, /^\.get\((?:e|ev|event)\.(?:key|code)\)/],
  [/(?:^|[^\w$.#])note\("$/, /^",/],
  [/(?:^|[^\w$.#])(?:castEvent|lines\.push)\(`$/, /^ \$\{(?:label|dbg\.lastKey)\}/],
  [/(?:^|[^\w$.#])castEvent\("touch layer: $/, /^ on"\)/],
  // Cache key of the mode row in js/receiver.js (PR 71).
  [/^\s*const $/, /^ = modes\.map\(/],
  [/\.dataset\.$/, /^ (?:=|[!=]==) key\s*[;)]/],
  [/\.dataset\.key (?:=|[!=]==) $/, /^\s*[;)]/],
];
// The remote key map: const KEYS = new Map([ followed by its first entry, or by no
// other changed line. Any other entry could be a credential.
const KEY_MAP = /^\s*const KEYS = new Map\(\[\s*$/;
const KEY_MAP_ENTRY = /^\s*\["Arrow(?:Up|Down|Left|Right)", "/;

// Sets known to be in memory (PRs 68, 71), called with one plain argument.
const HARMLESS_DELETE_RECEIVER = /(?:^|[^\w$.#])(?:camsUI\.collapsed|s\.failed)\.$/;
const HARMLESS_DELETE_ARGUMENT = /^\([\w$]+(?:\.[\w$]+)*\)/;

// Prose uses. The word must read as a plain word: lowercase, after a space (or
// at the start of the comment) and not followed by a value.
const PROSE_BEFORE = /(?:^|(?:^|\s)(?:[-*]|[^\s-]*[a-z][,.:;)]?)\s)\s*$/i;
const PROSE_AFTER = /^(?:$|[.,;](?:\s|$)|\)[\s.,:;]|\)$|\s+(?:$|[a-z(]|\$\{|->|"Unidentified"))/i;
// The word before "key" that makes it a credential: "API key", "SSH key".
const CREDENTIAL_WORD_BEFORE = new RegExp(
  `(?:^|[^a-z0-9])(?:${CREDENTIAL_QUALIFIERS.join('|')}|public|server|license|host|dsn|sentry|posthog|telemetry)[^a-z0-9]+$`,
  'i',
);
// Words that make the whole comment or paragraph about credentials.
const CREDENTIAL_TOPIC = /(?:^|[^a-z0-9])(?:api|bearer|credentials?|curl|encrypt\w*|env|openssl|passwords?|pem|private|ssh|tls)(?![a-z0-9])/i;

// True if a run of characters could be a credential value: 16 or more
// characters, or 6 or more with both letters and digits.
const looksLikeValue = (run) =>
  run.length >= 16 || (run.length >= 6 && /\d/.test(run) && /[A-Za-z]/.test(run));

// text: a whole comment or markdown line. Checked once per line.
const isCleanProse = (text) =>
  !CREDENTIAL_TOPIC.test(text) && !(text.match(/[\w+/=-]+/g) || []).some(looksLikeValue);

// Finds the comment on one JS or CSS line. inBlock: the line starts inside a
// block comment. Only comments that are certain count: a block comment opened at
// the start of a line, or "// " with no quote or slash before it (so a "//" in a
// string or URL is never taken for one). Returns { from, to, inBlock }, where
// inBlock is the state for the next line.
const NO_COMMENT = { from: 0, to: 0, inBlock: false };
const commentOn = (line, inBlock, path) => {
  const css = CSS_PATH.test(path);
  if (!css && !JS_PATH.test(path)) return NO_COMMENT;
  const open = inBlock ? null : line.match(/^\s*\/\*+/);
  if (inBlock || open) {
    const from = open ? open[0].length : 0;
    // "/**/" closes at once: look for the end from just after the opening "/*".
    const end = line.indexOf('*/', open ? open[0].indexOf('*') + 1 : 0);
    return end < 0 ? { from, to: line.length, inBlock: true } : { from, to: end, inBlock: false };
  }
  const slashes = css ? null : line.match(/^[^"'`/]*\/\/(?=\s|$)/);
  return slashes ? { from: slashes[0].length, to: line.length, inBlock: false } : NO_COMMENT;
};

// Returns (keyword, start, end) => boolean for one changed line. comment: from
// commentOn. next: the changed line right after it, or null.
const harmlessCheck = (line, comment, next, path) => {
  const js = JS_PATH.test(path);
  const prose = DOCS_PATH.test(path) ? { from: 0, to: line.length } : comment;
  let clean = null;
  return (keyword, start, end) => {
    const cut = (from) => (start - from > CONTEXT ? `\0${line.slice(start - CONTEXT, start)}` : line.slice(from, start));
    if (keyword === 'delete') {
      return js && HARMLESS_DELETE_RECEIVER.test(cut(0)) && HARMLESS_DELETE_ARGUMENT.test(line.slice(end, end + CONTEXT));
    }
    if (keyword !== 'key') return false;
    const word = line.slice(start, end);
    if (start >= prose.from && end <= prose.to) {
      if (word !== 'key' && word !== 'keys') return false;
      const before = cut(prose.from);
      const after = line.slice(end, Math.min(prose.to, end + CONTEXT));
      if (!PROSE_BEFORE.test(before) || !PROSE_AFTER.test(after) || CREDENTIAL_WORD_BEFORE.test(before)) return false;
      if (clean === null) clean = isCleanProse(line.slice(prose.from, prose.to));
      return clean;
    }
    if (!js) return false;
    if (word === 'KEYS' && KEY_MAP.test(line) && (next === null || KEY_MAP_ENTRY.test(next))) return true;
    const before = cut(0);
    const after = line.slice(end, end + CONTEXT);
    return HARMLESS_KEY_CODE.some(([b, a]) => b.test(before) && a.test(after));
  };
};

// Returns a reason if a line has a keyword as a whole word, else null.
const wholeWordHit = (line, wordSplit, isHarmless = () => false) => {
  for (const m of line.matchAll(wordSplit)) {
    const k = WHOLE_WORD_FORMS.get(m[0].toLowerCase());
    if (k && !isHarmless(k, m.index, m.index + m[0].length)) return `keyword "${k}"`;
  }
  return null;
};

const identifiersHit = (text) => {
  for (const ident of text.match(CODE_WORDS) || []) {
    const hit = identifierHit(ident);
    if (hit) return hit;
  }
  return null;
};

// Only added and removed lines carry the change; skip context lines, hunk
// headers and "\ No newline at end of file" markers. The API patch has no
// "---"/"+++" file headers, so a line starting with "---" is a removed line
// whose content starts with "--" and must be kept.
// Each entry is { text, comment }. Block comments are followed through context
// lines too, separately for the old and the new side, and forgotten at each hunk.
const changedLines = (patch, path) => {
  const out = [];
  let inBlock = { '-': false, '+': false };
  for (const l of String(patch).split(/\r?\n/)) {
    const sign = l[0];
    const text = l.slice(1);
    if (sign === '+' || sign === '-') {
      const comment = commentOn(text, inBlock[sign], path);
      inBlock[sign] = comment.inBlock;
      out.push({ text, comment });
    } else if (sign === '@') {
      inBlock = { '-': false, '+': false };
    } else if (sign === ' ') {
      for (const side of ['-', '+']) inBlock[side] = commentOn(text, inBlock[side], path).inBlock;
    }
  }
  return out;
};

const isEnvFile = (base) => base === '.env' || base.startsWith('.env.') || base.endsWith('.env');

// Returns a short reason string if the path matches a rule, else null.
const checkPath = (p) => {
  if (!p) return null;
  const base = basename(p);
  if (p === 'vercel.json' || base === 'vercel.json') return 'vercel.json';
  if (p.startsWith('.github/')) return '.github path';
  if (base === 'package.json') return 'package.json';
  if (LOCKFILES.has(base)) return 'lockfile';
  if (isEnvFile(base)) return 'env file';
  if (isTestsPath(p)) return null;
  const hit = wholeWordHit(p, PATH_WORDS) || identifiersHit(p);
  if (hit) return `${hit} in path`;
  return null;
};

// Lowercase extension of the basename ("" if none); ".gitignore" -> "gitignore".
const extension = (p) => {
  const base = basename(p);
  const i = base.lastIndexOf('.');
  return i < 0 ? '' : base.slice(i + 1).toLowerCase();
};

// Anything not known to be binary is expected to have a patch.
const isTextPath = (p) => !BINARY_EXTENSIONS.has(extension(p));

// Returns a short reason string if the patch matches a rule, else null.
// A missing patch is handled by fileReason. path: decides which exceptions for
// key and delete apply; without one there are none.
const checkPatch = (patch, path = '') => {
  if (!patch) return null;
  const lines = changedLines(patch, path);
  for (let i = 0; i < lines.length; i++) {
    const { text, comment } = lines[i];
    const next = i + 1 < lines.length ? lines[i + 1].text : null;
    const hit = wholeWordHit(text, CODE_WORDS, harmlessCheck(text, comment, next, path));
    if (hit) return `${hit} in patch`;
  }
  const hit = identifiersHit(lines.map((l) => l.text).join('\n'));
  return hit ? `${hit} in patch` : null;
};

// f: an entry from the pulls.listFiles API ({filename, previous_filename, patch}).
// Returns a log-safe reason string if this file forces risk:red, else null.
const fileReason = (f) => {
  const paths = [f.filename, f.previous_filename].filter((p) => typeof p === 'string' && p);
  for (const p of paths) {
    const r = checkPath(p);
    if (r) return sanitizeLog(`${r}: ${p}`);
  }
  // Patch keywords are ignored only when every path of the file is under tests/,
  // so moving a file into tests/ does not hide its content.
  if (paths.length > 0 && paths.every(isTestsPath)) return null;
  // No patch on a changed text file: the content was not seen, so fail closed.
  // changes === 0 (a pure rename, an empty new file) legitimately has no patch.
  if (!f.patch && f.changes !== 0 && paths.some(isTextPath)) {
    return sanitizeLog(`text file changed but the API returned no patch: ${f.filename}`);
  }
  // A rename that changes the extension mixes two file types: no exceptions then.
  const oneType = paths.every((p) => extension(p) === extension(paths[0]));
  const r = checkPatch(f.patch, oneType ? String(f.filename) : '');
  if (r) return sanitizeLog(`${r} of ${f.filename}`);
  return null;
};

module.exports = {
  KEYWORDS,
  DELETE_MATCHES_PARTS,
  WHOLE_WORD_KEYWORDS,
  BINARY_EXTENSIONS,
  LOCKFILES,
  CREDENTIAL_QUALIFIERS,
  CREDENTIAL_NOUNS,
  sanitizeLog,
  identifierParts,
  credentialIn,
  checkPath,
  checkPatch,
  fileReason,
};
