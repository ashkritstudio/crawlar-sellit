import mongoose from 'mongoose';

const priceHistorySchema = new mongoose.Schema(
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
      required: true,
      min: 0,
    },
    previousPrice: {
      type: Number,
      default: null,
      min: 0,
    },
    checkedAt: {
      type: Date,
      required: true,
      default: Date.now,
    },
    crawlJobId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'CrawlJob',
      default: null,
    },
  },
  {
    collection: 'price_history',
    versionKey: false,
  }
);

priceHistorySchema.index({
  competitorId: 1,
  brand: 1,
  model: 1,
  storage: 1,
  checkedAt: -1,
});
priceHistorySchema.index({ crawlJobId: 1 });
priceHistorySchema.index({ checkedAt: -1 });

export const PriceHistory = mongoose.model('PriceHistory', priceHistorySchema);
