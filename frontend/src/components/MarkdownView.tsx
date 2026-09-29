import { Box, Typography } from '@mui/material';

type InlineNode =
  | { type: 'text'; value: string }
  | { type: 'bold'; value: string }
  | { type: 'code'; value: string };

const INLINE_RE = /(\*\*([^*]+)\*\*)|(`([^`]+)`)/g;

function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const nodes: InlineNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;

  INLINE_RE.lastIndex = 0;
  while ((match = INLINE_RE.exec(text)) !== null) {
    if (match.index > last) nodes.push({ type: 'text', value: text.slice(last, match.index) });
    if (match[2] !== undefined) nodes.push({ type: 'bold', value: match[2] });
    else if (match[4] !== undefined) nodes.push({ type: 'code', value: match[4] });
    last = match.index + match[0].length;
    }
  if (last < text.length) nodes.push({ type: 'text', value: text.slice(last) });

  return nodes.map((n, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (n.type === 'bold') return <strong key={key}>{n.value}</strong>;
    if (n.type === 'code')
      return (
         <Typography key={key} component="code" variant="inherit" sx={{ bgcolor: 'rgba(255,255,255,0.1)', borderRadius: 0.5, px: 0.5 }}>
           {n.value}
          </Typography>
       );
    return <span key={key}>{n.value}</span>;
   });
}

function isCodeFence(line: string): boolean {
  return /^\s*```/.test(line);
}

export default function MarkdownView({ text }: { text: string }) {
  const lines = text.split('\n');
  const blocks: React.ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (isCodeFence(line)) {
      const code: string[] = [];
      i += 1;
      while (i < lines.length && !isCodeFence(lines[i])) {
        code.push(lines[i]);
        i += 1;
       }
      if (i < lines.length) i += 1; // skip closing fence
      blocks.push(
         <Box
          key={`blk-${key++}`}
          component="pre"
          sx={{ bgcolor: 'rgba(0,0,0,0.35)', borderRadius: 1.5, p: 1.5, overflow: 'auto', my: 1 }}
         >
           <Typography variant="caption" sx={{ fontFamily: 'monospace', whiteSpace: 'pre' }}>
            {code.join('\n')}
           </Typography>
         </Box>,
       );
       continue;
    }

    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const variant = (level <= 1 ? 'h6' : level === 2 ? 'subtitle2' : 'body2') as
        'h6' | 'subtitle2' | 'body2';
      blocks.push(
         <Typography key={`blk-${key++}`} variant={variant} sx={{ fontWeight: 600, mt: 1.5, mb: 0.5 }}>
          {renderInline(heading[2], `h${key}`)}
         </Typography>,
       );
       i += 1;
       continue;
    }

    if (/^\s*[-*+]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*+]\s+/, ''));
        i += 1;
       }
      blocks.push(
         <Box key={`blk-${key++}`} sx={{ pl: 2, my: 0.5 }}>
           {items.map((it, idx) => (
             <Box key={`li-${key}-${idx}`} sx={{ position: 'relative', py: 0.25 }}>
               <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
                 {`• ${renderInline(it, `li-${key}-${idx}`)}`}
               </Typography>
             </Box>
            ))}
         </Box>,
       );
       continue;
    }

    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ''));
        i += 1;
       }
      blocks.push(
         <Box key={`blk-${key++}`} sx={{ pl: 2, my: 0.5 }}>
           {items.map((it, idx) => (
             <Box key={`oli-${key}-${idx}`} sx={{ py: 0.25 }}>
               <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
                 {`${idx + 1}. ${renderInline(it, `oli-${key}-${idx}`)}`}
               </Typography>
             </Box>
            ))}
         </Box>,
       );
       continue;
    }

    if (line.trim() === '') {
      i += 1;
      continue;
    }

    blocks.push(
       <Typography key={`blk-${key++}`} variant="body2" sx={{ whiteSpace: 'pre-wrap', py: 0.25 }}>
         {renderInline(line, `p${key}`)}
       </Typography>,
    );
    i += 1;
   }

  return <Box>{blocks}</Box>;
}
