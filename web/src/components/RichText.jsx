import React from "react";

// Küçük ve güvenli Markdown alt kümesi: **kalın**, `kod`, ```blok```, satır başı "- " listeleri.
// innerHTML kullanılmaz; her parça React elemanı olarak üretilir.
function inline(text, keyBase) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) out.push(<strong key={`${keyBase}-${i++}`}>{tok.slice(2, -2)}</strong>);
    else out.push(<code key={`${keyBase}-${i++}`}>{tok.slice(1, -1)}</code>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export default function RichText({ text }) {
  if (!text) return null;
  const blocks = text.split(/```/);
  return blocks.map((block, bi) => {
    if (bi % 2 === 1) {
      const body = block.replace(/^[a-z0-9]*\n/i, "");
      return <pre key={bi}><code>{body}</code></pre>;
    }
    const lines = block.split("\n");
    const nodes = [];
    let list = [];
    const flush = () => {
      if (list.length) {
        nodes.push(<ul key={`ul-${bi}-${nodes.length}`}>{list}</ul>);
        list = [];
      }
    };
    lines.forEach((line, li) => {
      const item = line.match(/^\s*[-*•]\s+(.*)/);
      if (item) {
        list.push(<li key={li}>{inline(item[1], `${bi}-${li}`)}</li>);
      } else {
        flush();
        if (line.trim()) nodes.push(<p key={`p-${bi}-${li}`}>{inline(line, `${bi}-${li}`)}</p>);
      }
    });
    flush();
    return <React.Fragment key={bi}>{nodes}</React.Fragment>;
  });
}
