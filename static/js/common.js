async function api(path, body, extra) {
  const options = body === undefined
    ? { headers: { Accept: "application/json" } }
    : {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(body),
      };
  if (extra && extra.signal) {
    options.signal = extra.signal;
  }
  const response = await fetch(path, options);
  let data = {};
  try {
    data = await response.json();
  } catch (_error) {
    data = {};
  }
  if (!response.ok) {
    const error = new Error(data.error || "The request failed.");
    error.status = response.status;
    error.details = data.details || [];
    error.payload = data;
    throw error;
  }
  return data;
}

function storageGet(key) {
  const raw = sessionStorage.getItem(key);
  if (!raw) {
    return null;
  }
  try {
    return JSON.parse(raw);
  } catch (_error) {
    return null;
  }
}

function storageSet(key, value) {
  sessionStorage.setItem(key, JSON.stringify(value));
}

function errorText(error) {
  const details = (error.details || []).join(" ");
  const reason = error.payload && error.payload.terminationReason
    ? ` [termination: ${error.payload.terminationReason}]`
    : "";
  return [`${error.message || "The request failed."}${reason}`, details].filter(Boolean).join(" ");
}
