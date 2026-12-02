import mongoose from 'mongoose';

export const PRICE_STATUSES = [
  'SUCCESS',
  'FAILED',
  'UNAVAILABLE',
  'EXTRA_QUESTION_STOPPED',
];

const competitorPriceSchema = new mongoose.Schema(
  {
    competitorId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'Competitor',
      required: true,
    },
    brand: {
      type: String,
      required: true,
      trim: true,
    },
    model: {
      type: String,
      required: true,
      trim: true,
    },
    storage: {
      type: String,
      required: true,
      trim: true,
    },
    uptoPrice: {
      type: Number,
      default: null,
      min: 0,
    },
    currency: {
      type: String,
      required: true,
      enum: ['INR'],
      default: 'INR',
    },
    status: {
      type: String,
      required: true,
      enum: PRICE_STATUSES,
    },
    sourceUrl: {
      type: String,
      default: null,
      trim: true,
    },
    checkedAt: {
      type: Date,
      required: true,
      default: Date.now,
    },
    lastSuccessfulAt: {
      type: Date,
      default: null,
    },
    lastError: {
      type: String,
      default: null,
    },
  },
  {
    collection: 'competitor_prices',
    versionKey: false,
  }
);

// Prevent duplicate latest-price records for the same competitor, brand, model, and storage
competitorPriceSchema.index(
  { competitorId: 1, brand: 1, model: 1, storage: 1 },
  { unique: true }
);
competitorPriceSchema.index({ brand: 1, model: 1, storage: 1 });
competitorPriceSchema.index({ status: 1, checkedAt: -1 });
competitorPriceSchema.index({ checkedAt: -1 });

export const CompetitorPrice = mongoose.model('CompetitorPrice', competitorPriceSchema);
