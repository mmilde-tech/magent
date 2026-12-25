export type Profile = {
  displayName: string;
  avatarUrl: string | null;
};

export function headerText(profile: Profile): string {
  const suffix = profile.avatarUrl.length > 0 ? " *" : "";
  return profile.displayName + suffix;
}