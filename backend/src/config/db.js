import mongoose from 'mongoose';
import { env } from './env.js';
import { logger } from './logger.js';
import { Phone } from '../models/Phone.js';
import { Competitor } from '../models/Competitor.js';
import { CompetitorPrice } from '../models/CompetitorPrice.js';
import { PriceHistory } from '../models/PriceHistory.js';
import { CrawlJob } from '../models/CrawlJob.js';
import { CrawlLog } from '../models/CrawlLog.js';
import { AdminUser } from '../models/AdminUser.js';

const ALL_MODELS = [
  Phone,
  Competitor,
  CompetitorPrice,
  PriceHistory,
  CrawlJob,
  CrawlLog,
  AdminUser,
];

export async function ensureIndexes() {
  for (const model of ALL_MODELS) {
    await model.createIndexes();
  }
  logger.info('MongoDB indexes verified/created', {
    collections: ALL_MODELS.map((m) => m.collection.name),
  });
}

export async function connectDatabase(uri = env.MONGODB_URI, dbName = env.MONGODB_DB_NAME) {
  if (!uri) {
    throw new Error('Cannot connect to MongoDB: URI is missing.');
  }

  mongoose.set('strictQuery', true);

  await mongoose.connect(uri, {
    dbName,
    maxPoolSize: 10,
    serverSelectionTimeoutMS: 10000,
    socketTimeoutMS: 45000,
  });

  logger.info('Connected to MongoDB', {
    dbName: mongoose.connection.name,
    host: mongoose.connection.host,
  });

  await ensureIndexes();
  return mongoose.connection;
}

export async function disconnectDatabase() {
  if (mongoose.connection.readyState !== 0) {
    await mongoose.disconnect();
    logger.info('Disconnected from MongoDB');
  }
}

export function getDatabaseHealth() {
  const states = {
    0: 'disconnected',
    1: 'connected',
    2: 'connecting',
    3: 'disconnecting',
  };
  return states[mongoose.connection.readyState] || 'unknown';
}
