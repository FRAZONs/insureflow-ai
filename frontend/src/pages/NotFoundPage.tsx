import { Link } from 'react-router-dom';

export function NotFoundPage() {
  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-2 text-center">
      <h1 className="text-2xl font-semibold text-fg">Page not found</h1>
      <p className="text-sm text-fg-muted">The page you are looking for does not exist.</p>
      <Link to="/" className="text-accent hover:underline">
        Go home
      </Link>
    </div>
  );
}
