import { createPhone, listPhones, updatePhoneStatus } from '../services/phoneService.js';

export async function getPhonesHandler(req, res, next) {
  try {
    const result = await listPhones(req.validatedQuery || {});
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}

export async function createPhoneHandler(req, res, next) {
  try {
    const phone = await createPhone(req.body);
    res.status(201).json({
      success: true,
      data: phone,
    });
  } catch (error) {
    next(error);
  }
}

export async function updatePhoneHandler(req, res, next) {
  try {
    const updated = await updatePhoneStatus(req.params.id, req.body);
    res.status(200).json({
      success: true,
      data: updated,
    });
  } catch (error) {
    next(error);
  }
}
