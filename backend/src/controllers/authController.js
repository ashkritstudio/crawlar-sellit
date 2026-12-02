import { loginAdmin } from '../services/authService.js';

export async function loginHandler(req, res, next) {
  try {
    const result = await loginAdmin(req.body);
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}

export async function meHandler(req, res) {
  res.status(200).json({
    success: true,
    data: {
      user: req.admin,
    },
  });
}
