export const isRetryableAssetError = (error) => error?.retryable === true;

export const retryableAssetError = (message) => {
  const error = new Error(message);
  error.retryable = true;
  return error;
};
