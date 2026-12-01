import { z } from 'zod';

/** Client-side mirror of FR-ID-01/02. The server stays authoritative (e.g. WEAK_PASSWORD for common passwords). */
export const registerSchema = z
  .object({
    full_name: z.string().trim().min(2, 'Enter your full name').max(120),
    email: z.string().trim().min(1, 'Email is required').email('Enter a valid email'),
    phone: z
      .string()
      .trim()
      .regex(/^(\+?\d{10,15})?$/, 'Enter 10–15 digits, optionally starting with +')
      .optional(),
    password: z
      .string()
      .min(10, 'Password must be at least 10 characters')
      .max(128)
      .regex(/[A-Za-z]/, 'Password needs at least one letter')
      .regex(/\d/, 'Password needs at least one digit'),
    confirm_password: z.string(),
  })
  .refine((v) => v.password === v.confirm_password, {
    path: ['confirm_password'],
    message: 'Passwords do not match',
  });

export type RegisterValues = z.infer<typeof registerSchema>;
