import {
  cancelCrawlJob,
  getCrawlerLogs,
  getCrawlerProgress,
  getCrawlerStatus,
  pauseCrawlJob,
  resumeCrawlJob,
  triggerManualCrawl,
} from '../services/crawlerService.js';

export async function getCrawlerStatusHandler(req, res, next) {
  try {
    const result = await getCrawlerStatus(req.validatedQuery || {});
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}

export async function getCrawlerProgressHandler(req, res, next) {
  try {
    const jobId = req.params?.jobId || req.validatedQuery?.jobId;
    const result = await getCrawlerProgress({
      jobId,
      competitor: req.validatedQuery?.competitor,
    });
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}

export async function getCrawlerLogsHandler(req, res, next) {
  try {
    const result = await getCrawlerLogs(req.validatedQuery || {});
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}

export async function runCrawlerHandler(req, res, next) {
  try {
    const job = await triggerManualCrawl({
      competitor: req.body.competitor,
      brand: req.body.brand || null,
      adminEmail: req.admin?.email,
    });
    res.status(202).json({
      success: true,
      data: job,
    });
  } catch (error) {
    next(error);
  }
}

export async function pauseCrawlerHandler(req, res, next) {
  try {
    const job = await pauseCrawlJob({
      jobId: req.body?.jobId,
      competitor: req.body?.competitor,
      adminEmail: req.admin?.email,
    });
    res.status(200).json({
      success: true,
      data: job,
    });
  } catch (error) {
    next(error);
  }
}

export async function resumeCrawlerHandler(req, res, next) {
  try {
    const job = await resumeCrawlJob({
      jobId: req.body?.jobId,
      competitor: req.body?.competitor,
      adminEmail: req.admin?.email,
    });
    res.status(200).json({
      success: true,
      data: job,
    });
  } catch (error) {
    next(error);
  }
}

export async function cancelCrawlerHandler(req, res, next) {
  try {
    const job = await cancelCrawlJob({
      jobId: req.body?.jobId,
      competitor: req.body?.competitor,
      adminEmail: req.admin?.email,
    });
    res.status(200).json({
      success: true,
      data: job,
    });
  } catch (error) {
    next(error);
  }
}
