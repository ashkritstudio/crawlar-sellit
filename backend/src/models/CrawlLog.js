import mongoose from 'mongoose';

const crawlLogSchema = new mongoose.Schema(
  {
    crawlJobId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'CrawlJob',
      default: null,
    },
    competitor: {
      type: String,
      required: true,
      trim: true,
    },
    level: {
      type: String,
      required: true,
      enum: ['INFO', 'WARN', 'ERROR'],
      default: 'INFO',
    },
    message: {
      type: String,
      required: true,
    },
    brand: {
      type: String,
      default: null,
      trim: true,
    },
    model: {
      type: String,
      default: null,
      trim: true,
    },
    storage: {
      type: String,
      default: null,
      trim: true,
    },
    scanStatus: {
      type: String,
      default: null,
    },
    metadata: {
      type: mongoose.Schema.Types.Mixed,
      default: {},
    },
    createdAt: {
      type: Date,
      default: Date.now,
    },
  },
  {
    collection: 'crawl_logs',
    versionKey: false,
  }
);

crawlLogSchema.index({ crawlJobId: 1, createdAt: -1 });
crawlLogSchema.index({ competitor: 1, level: 1, createdAt: -1 });
crawlLogSchema.index({ createdAt: -1 });

export const CrawlLog = mongoose.model('CrawlLog', crawlLogSchema);
