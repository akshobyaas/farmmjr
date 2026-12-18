// Which text to show when an API call fails.
//
// The backend's `detail` messages are English only. When the server is down
// (5xx) or can't be reached, its message adds nothing the app's own
// translated text doesn't say, so show the translated text instead; a farmer
// using the app in Kannada otherwise got an English error. A 4xx carries
// specific guidance about their request ("Location not found. Please check
// the spelling."), so that is kept until those messages are translated too.
export function errorMessage(err, translatedFallback) {
  const response = err?.response;
  if (!response || response.status >= 500) return translatedFallback;
  return response.data?.detail || translatedFallback;
}
