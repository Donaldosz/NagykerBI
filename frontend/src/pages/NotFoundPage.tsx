// An address the pages do not know.
import { useEffect } from "react";
import { Link } from "react-router";

import { T } from "../strings";

export function NotFoundPage() {
  useEffect(() => { document.title = T.pageTitle(T.notFound.title); }, []);
  return (
    <article>
      <h1>{T.notFound.title}</h1>
      <p><Link to="/">{T.notFound.back}</Link></p>
    </article>
  );
}
