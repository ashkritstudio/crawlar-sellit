import {
  createCompetitor,
  listCompetitors,
  updateCompetitor,
} from '../services/competitorService.js';

export async function getCompetitorsHandler(req, res, next) {
  try {
    const result = await listCompetitors(req.validatedQuery || {});
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}

export async function createCompetitorHandler(req, res, next) {
  try {
    const competitor = await createCompetitor(req.body);
    res.status(201).json({
      success: true,
      data: competitor,
    });
  } catch (error) {
    next(error);
  }
}

export async function updateCompetitorHandler(req, res, next) {
  try {
    const updated = await updateCompetitor(req.params.id, req.body);
    res.status(200).json({
      success: true,
      data: updated,
    });
  } catch (error) {
    next(error);
  }
}
