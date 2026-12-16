import { inspect } from 'node:util';

const LEVELS = Object.freeze({ debug: 10, info: 20, warn: 30, error: 40 });

function formatMeta(meta) {
  if (meta === undefined) return '';
  if (meta instanceof Error) return ` ${meta.stack || meta.message}`;
  if (typeof meta === 'string') return ` ${meta}`;
  return ` ${inspect(meta, { depth: 4, breakLength: 120 })}`;
}

/** Small dependency-free logger with timestamps and levels. */
export function createLogger(level = 'info') {
  let threshold = LEVELS[level] ?? LEVELS.info;
  const write = (name, stream, message, meta) => {
    if (LEVELS[name] < threshold) return;
    const line = `[${new Date().toISOString()}] [${name.toUpperCase()}] ${message}${formatMeta(meta)}`;
    stream(line);
  };
  return {
    level,
    debug: (message, meta) => write('debug', console.log, message, meta),
    info: (message, meta) => write('info', console.log, message, meta),
    warn: (message, meta) => write('warn', console.warn, message, meta),
    error: (message, meta) => write('error', console.error, message, meta),
  };
}
