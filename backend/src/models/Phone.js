import mongoose from 'mongoose';

const phoneSchema = new mongoose.Schema(
  {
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
    active: {
      type: Boolean,
      default: true,
    },
  },
  {
    collection: 'phones',
    timestamps: true,
    versionKey: false,
  }
);

phoneSchema.index({ brand: 1, model: 1, storage: 1 }, { unique: true });
phoneSchema.index({ active: 1, brand: 1, model: 1 });

export const Phone = mongoose.model('Phone', phoneSchema);
