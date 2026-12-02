import mongoose from 'mongoose';

const competitorSchema = new mongoose.Schema(
  {
    name: {
      type: String,
      required: true,
      trim: true,
    },
    homepage: {
      type: String,
      required: true,
      trim: true,
    },
    active: {
      type: Boolean,
      default: true,
    },
    crawlerType: {
      type: String,
      required: true,
      trim: true,
      enum: ['playwright_ui', 'api', 'manual'],
      default: 'playwright_ui',
    },
  },
  {
    collection: 'competitors',
    timestamps: { createdAt: 'createdAt', updatedAt: false },
    versionKey: false,
  }
);

competitorSchema.index({ name: 1 }, { unique: true });
competitorSchema.index({ active: 1 });

export const Competitor = mongoose.model('Competitor', competitorSchema);
