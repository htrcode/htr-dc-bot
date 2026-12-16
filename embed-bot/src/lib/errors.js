/** An error whose message is safe and useful to show directly to a Discord user. */
export class UserError extends Error {
  constructor(message) {
    super(message);
    this.name = 'UserError';
  }
}

export function isUnknownInteraction(error) {
  return error?.code === 10062 || /unknown interaction/i.test(String(error?.message ?? ''));
}

export function isAlreadyAcknowledged(error) {
  return error?.code === 40060 || /already been acknowledged/i.test(String(error?.message ?? ''));
}

export function isUnknownMessage(error) {
  return error?.code === 10008 || /unknown message/i.test(String(error?.message ?? ''));
}

export function isUnknownChannel(error) {
  return error?.code === 10003 || /unknown channel/i.test(String(error?.message ?? ''));
}

export function isMissingAccess(error) {
  return error?.code === 50001;
}

export function isMissingPermissions(error) {
  return error?.code === 50013;
}

export function describeDiscordError(error) {
  if (!error) return 'unknown error';
  if (error.code === 50013) return 'missing permissions';
  if (error.code === 50001) return 'missing access';
  if (error.code === 10003) return 'channel not found';
  return error.code ? `Discord error ${error.code}` : 'unexpected error';
}
