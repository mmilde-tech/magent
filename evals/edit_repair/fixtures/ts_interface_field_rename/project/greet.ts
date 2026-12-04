import type { User } from "./types";

export function greet(user: User): string {
  return `Hi ${user.name} (#${user.id})`;
}