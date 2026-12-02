import bcrypt from 'bcryptjs';
import jwt from 'jsonwebtoken';
import { env } from '../config/env.js';
import { AdminUser } from '../models/AdminUser.js';
import { AppError } from '../middleware/errorHandler.js';

export async function loginAdmin({ email, password }) {
  const normalizedEmail = email.trim().toLowerCase();
  const user = await AdminUser.findOne({ email: normalizedEmail }).select('+passwordHash');

  if (!user || !user.active) {
    throw new AppError(401, 'INVALID_CREDENTIALS', 'Invalid email or password.');
  }

  const isValid = await bcrypt.compare(password, user.passwordHash);
  if (!isValid) {
    throw new AppError(401, 'INVALID_CREDENTIALS', 'Invalid email or password.');
  }

  user.lastLoginAt = new Date();
  await user.save();

  const token = jwt.sign(
    {
      sub: user._id.toString(),
      email: user.email,
      role: user.role,
    },
    env.JWT_SECRET,
    { expiresIn: env.JWT_EXPIRES_IN }
  );

  return {
    token,
    user: {
      id: user._id.toString(),
      name: user.name,
      email: user.email,
      role: user.role,
      lastLoginAt: user.lastLoginAt,
    },
  };
}

export async function createOrUpdateAdmin({ name, email, password, role = 'admin' }) {
  const normalizedEmail = email.trim().toLowerCase();
  const passwordHash = await bcrypt.hash(password, 12);

  const admin = await AdminUser.findOneAndUpdate(
    { email: normalizedEmail },
    {
      $set: {
        name: name.trim(),
        email: normalizedEmail,
        passwordHash,
        role,
        active: true,
      },
    },
    { upsert: true, new: true, setDefaultsOnInsert: true }
  );

  return {
    id: admin._id.toString(),
    name: admin.name,
    email: admin.email,
    role: admin.role,
    active: admin.active,
  };
}
