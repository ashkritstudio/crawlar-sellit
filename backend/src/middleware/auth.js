import jwt from 'jsonwebtoken';
import { env } from '../config/env.js';
import { AdminUser } from '../models/AdminUser.js';
import { AppError } from './errorHandler.js';

export async function requireAdminAuth(req, _res, next) {
  try {
    const authHeader = req.headers.authorization;
    if (!authHeader || !authHeader.startsWith('Bearer ')) {
      return next(new AppError(401, 'UNAUTHORIZED', 'Missing Bearer authorization token.'));
    }

    const token = authHeader.slice('Bearer '.length).trim();
    if (!token) {
      return next(new AppError(401, 'UNAUTHORIZED', 'Empty authorization token.'));
    }

    const decoded = jwt.verify(token, env.JWT_SECRET);
    const admin = await AdminUser.findById(decoded.sub).lean();

    if (!admin || !admin.active) {
      return next(
        new AppError(401, 'UNAUTHORIZED', 'Admin account is inactive or does not exist.')
      );
    }

    req.admin = {
      id: admin._id.toString(),
      email: admin.email,
      name: admin.name,
      role: admin.role,
    };

    return next();
  } catch (error) {
    return next(error);
  }
}
