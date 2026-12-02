import dotenv from 'dotenv';
import { z } from 'zod';

dotenv.config();

const envSchema = z.object({
  NODE_ENV: z.enum(['development', 'production', 'test']).default('development'),
  PORT: z.coerce.number().int().min(1).max(65535).default(5000),
  MONGODB_URI: z.string().min(1, 'MONGODB_URI is required').optional(),
  MONGODB_DB_NAME: z.string().min(1).default('sellit_price_tracker'),
  CORS_ORIGINS: z.string().default('http://localhost:5173'),
  JWT_SECRET: z
    .string()
    .min(16, 'JWT_SECRET must be at least 16 characters long')
    .default('test_jwt_secret_key_for_local_testing_only'),
  JWT_EXPIRES_IN: z.string().default('12h'),
  ADMIN_SEED_NAME: z.string().default('Sellit Admin'),
  ADMIN_SEED_EMAIL: z.string().email().optional(),
  ADMIN_SEED_PASSWORD: z.string().min(8).optional(),
  LOG_LEVEL: z.enum(['debug', 'info', 'warn', 'error']).default('info'),
});

const parsed = envSchema.safeParse(process.env);

if (!parsed.success) {
  const details = parsed.error.issues
    .map((issue) => `${issue.path.join('.')}: ${issue.message}`)
    .join('; ');
  throw new Error(`Invalid environment configuration: ${details}`);
}

const data = parsed.data;

if (data.NODE_ENV !== 'test' && !data.MONGODB_URI) {
  throw new Error('Invalid environment configuration: MONGODB_URI is required outside test mode.');
}

if (data.NODE_ENV === 'production' && data.JWT_SECRET.startsWith('test_jwt_secret')) {
  throw new Error('Invalid environment configuration: Strong JWT_SECRET is required in production.');
}

if (
  data.NODE_ENV === 'production' &&
  data.CORS_ORIGINS.split(',').some((o) => o.trim() === '*')
) {
  throw new Error('Invalid environment configuration: Wildcard CORS_ORIGINS (*) is disallowed in production.');
}

export const env = {
  ...data,
  corsOriginsList: data.CORS_ORIGINS.split(',')
    .map((origin) => origin.trim())
    .filter(Boolean),
};
