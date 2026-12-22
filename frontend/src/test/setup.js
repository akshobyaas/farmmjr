import '@testing-library/jest-dom';
import { configure } from '@testing-library/react';
import '../i18n';

// waitFor/findBy give up after 1 s by default. Pages that load in two steps
// (e.g. CropHealthPage: trackers, then that tracker's diary) can take longer
// when the machine is busy -- such as the pre-commit hook running the backend
// suite alongside -- and failed at random. 5 s stays well inside the 15 s
// per-test limit in vite.config.js, and passing tests still finish as soon
// as their assertions hold.
configure({ asyncUtilTimeout: 5000 });
