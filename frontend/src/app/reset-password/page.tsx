import { PasswordLinkPage } from '@/components/accounts/PasswordLinkPage';

export default function ResetPasswordPage() {
  return <PasswordLinkPage action="reset-password" title="Reset your password" intro="Choose a new password. This signs you out everywhere else." />;
}
