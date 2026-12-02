import { AppError } from './errorHandler.js';

export function validate({ body, query, params } = {}) {
  return (req, _res, next) => {
    try {
      if (body) {
        const parsed = body.safeParse(req.body);
        if (!parsed.success) {
          return next(
            new AppError(
              400,
              'VALIDATION_ERROR',
              'Request body validation failed.',
              parsed.error.issues.map((i) => ({
                path: i.path.join('.'),
                message: i.message,
              }))
            )
          );
        }
        req.body = parsed.data;
      }

      if (query) {
        const parsed = query.safeParse(req.query);
        if (!parsed.success) {
          return next(
            new AppError(
              400,
              'VALIDATION_ERROR',
              'Query parameter validation failed.',
              parsed.error.issues.map((i) => ({
                path: i.path.join('.'),
                message: i.message,
              }))
            )
          );
        }
        req.validatedQuery = parsed.data;
      }

      if (params) {
        const parsed = params.safeParse(req.params);
        if (!parsed.success) {
          return next(
            new AppError(
              400,
              'VALIDATION_ERROR',
              'Route parameter validation failed.',
              parsed.error.issues.map((i) => ({
                path: i.path.join('.'),
                message: i.message,
              }))
            )
          );
        }
        req.params = parsed.data;
      }

      return next();
    } catch (error) {
      return next(error);
    }
  };
}
