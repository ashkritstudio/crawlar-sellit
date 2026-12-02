import mongoose from 'mongoose';

export const CRAWL_JOB_STATUSES = [
  'PENDING',
  'RUNNING',
  'PAUSED',
  'COMPLETED',
  'CANCELLED',
  'FAILED',
  'ABORTED_BLOCKED',
];

export const CRAWL_CONTROL_SIGNALS = ['NONE', 'PAUSE', 'RESUME', 'CANCEL'];

const currentItemSchema = new mongoose.Schema(
  {
    brand: { type: String, default: null },
    model: { type: String, default: null },
    storage: { type: String, default: null },
    variantKey: { type: String, default: null },
  },
  { _id: false }
);

const crawlJobSchema = new mongoose.Schema(
  {
    competitor: {
      type: String,
      required: true,
      trim: true,
    },
    competitorId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'Competitor',
      default: null,
    },
    startedAt: {
      type: Date,
      default: null,
    },
    completedAt: {
      type: Date,
      default: null,
    },
    pausedAt: {
      type: Date,
      default: null,
    },
    resumedAt: {
      type: Date,
      default: null,
    },
    cancelledAt: {
      type: Date,
      default: null,
    },
    heartbeatAt: {
      type: Date,
      default: null,
    },
    status: {
      type: String,
      required: true,
      enum: CRAWL_JOB_STATUSES,
      default: 'PENDING',
    },
    controlSignal: {
      type: String,
      enum: CRAWL_CONTROL_SIGNALS,
      default: 'NONE',
    },
    scheduleSlotKey: {
      type: String,
      default: undefined,
    },
    brandFilter: {
      type: String,
      default: null,
      trim: true,
    },
    totalPhones: {
      type: Number,
      default: 0,
      min: 0,
    },
    processedPhones: {
      type: Number,
      default: 0,
      min: 0,
    },
    progressPercent: {
      type: Number,
      default: 0,
      min: 0,
      max: 100,
    },
    successful: {
      type: Number,
      default: 0,
      min: 0,
    },
    failed: {
      type: Number,
      default: 0,
      min: 0,
    },
    unavailable: {
      type: Number,
      default: 0,
      min: 0,
    },
    extraQuestionStopped: {
      type: Number,
      default: 0,
      min: 0,
    },
    resumeCount: {
      type: Number,
      default: 0,
      min: 0,
    },
    currentItem: {
      type: currentItemSchema,
      default: null,
    },
    workerId: {
      type: String,
      default: null,
    },
    triggerType: {
      type: String,
      enum: ['MANUAL', 'SCHEDULED'],
      default: 'MANUAL',
    },
    triggeredBy: {
      type: String,
      default: null,
    },
    errorMessage: {
      type: String,
      default: null,
    },
    createdAt: {
      type: Date,
      default: Date.now,
    },
  },
  {
    collection: 'crawl_jobs',
    versionKey: false,
  }
);

crawlJobSchema.index({ status: 1, createdAt: -1 });
crawlJobSchema.index({ competitor: 1, startedAt: -1 });
crawlJobSchema.index({ createdAt: -1 });
crawlJobSchema.index({ scheduleSlotKey: 1 }, { unique: true, sparse: true });

export const CrawlJob = mongoose.model('CrawlJob', crawlJobSchema);
