import { env } from './env.js';

const LEVEL_WEIGHT = {
  debug: 10,
  info: 20,
  warn: 30,
  error: 40,
};

const currentWeight = LEVEL_WEIGHT[env.LOG_LEVEL] ?? LEVEL_WEIGHT.info;

function writeLog(level, message, meta = {}) {
  if ((LEVEL_WEIGHT[level] ?? 20) < currentWeight) {
    return;
  }

  const entry = {
    timestamp: new Date().toISOString(),
    level,
    service: 'sellit-backend',
    message,
    ...meta,
  };

  const line = JSON.stringify(entry);
  if (level === 'error') {
    console.error(line);
  } else if (level === 'warn') {
    console.warn(line);
  } else {
    console.log(line);
  }
}

export const logger = {
  debug: (message, meta) => writeLog('debug', message, meta),
  info: (message, meta) => writeLog('info', message, meta),
  warn: (message, meta) => writeLog('warn', message, meta),
  error: (message, meta) => writeLog('error', message, meta),
};
