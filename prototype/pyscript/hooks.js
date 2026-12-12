// Step 9: what a site could do to activate the package without a line in the user's script.
// Imported by the pages before PyScript runs their <script type="py">.
import { hooks } from "https://cdn.jsdelivr.net/npm/@pyscript/core@0.7.31/dist/core.js";

const activate = "import webserial_proto\nwebserial_proto.activate()\n";
hooks.main.codeBeforeRun.add(activate);
hooks.main.codeBeforeRunAsync.add(activate);
