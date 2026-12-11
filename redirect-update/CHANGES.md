Manual edits (files not included in full)

templates/home.html
- file input: accept=".sql,.prisma"
- const allowedExtensions = ['sql', 'prisma'];
- helper text: Supported: .sql, .prisma
- feature card text: Generate code for Flask, FastAPI, or Express.js based on your stack.

templates/generator.html
1. Delete the extraction_error alert block.
2. Replace the whole <select id="language"> with:

<select class="select" id="language">
    <option value="" disabled selected>Select Framework</option>
    {% for name, modes in frameworks %}
    <option value="{{ name }}" data-modes="{{ modes | join(',') }}">{{ name }}</option>
    {% endfor %}
</select>

3. In .code-header, before the copy button:
<select class="select d-none w-auto ms-auto me-2" id="fileSelect"></select>

4. Under .code-box:
<ul id="notesBox" class="small text-muted mt-3"></ul>

5. In the script add:

const fileSelect = document.getElementById('fileSelect');
const notesBox = document.getElementById('notesBox');
const languageSelect = document.getElementById('language');
const outputSelect = document.getElementById('outputMode');
let generatedFiles = [];

languageSelect.addEventListener('change', () => {
    const modes = (languageSelect.selectedOptions[0].dataset.modes || '').split(',');
    Array.from(outputSelect.options).forEach((option) => {
        option.disabled = !modes.includes(option.value);
    });
    if (outputSelect.selectedOptions[0].disabled) outputSelect.value = 'endpoint';
});

fileSelect.addEventListener('change', () => {
    codeContent.textContent = generatedFiles[Number(fileSelect.value)].code;
});

6. Change `if (!table || !method)` to `if (!table || !method || !lang)`; spinner text to "Generating your code...".

7. Replace the `if (data.success) { ... } else { ... }` block with:

if (data.success) {
    generatedFiles = data.files;
    fileSelect.innerHTML = '';
    data.files.forEach((file, index) => fileSelect.add(new Option(file.name, index)));
    fileSelect.classList.toggle('d-none', data.files.length < 2);
    codeContent.textContent = data.files[0].code;
    currentLangLabel.textContent = getLangLabel(lang);
    notesBox.innerHTML = '';
    data.notes.forEach((note) => {
        const li = document.createElement('li');
        li.textContent = note;
        notesBox.appendChild(li);
    });
    showNotification('Code generated successfully!', 'success');
} else {
    codeContent.textContent = `Generation failed: ${data.error}`;
    showNotification(data.error || 'Failed to generate code', 'error');
}

8. Replace the download handler and delete getFileExtension():

downloadBtn.addEventListener('click', () => {
    if (!generatedFiles.length) {
        showNotification('Generate code before downloading.', 'error');
        return;
    }
    generatedFiles.forEach((file) => {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([file.code], { type: 'text/plain' }));
        link.download = file.name;
        link.click();
        URL.revokeObjectURL(link.href);
    });
});

test/test_routes.py
- remove imports: `from unittest.mock import patch` and `from routes.route import GeminiError, schema_for_table`
- delete: test_gemini_failure_is_a_gateway_error, test_sql_tables_are_extracted_without_gemini,
  test_sql_prompt_context_is_limited_to_selected_and_related_tables, test_generated_code_is_persisted_in_cache,
  test_sample_upload_tolerates_missing_generation_cache_table, test_cache_cleanup_tolerates_database_schema_errors,
  test_gemini_model_can_be_configured, test_output_mode_is_sent_to_generator, test_error_never_returned_as_code_comment,
  and the four test_sqlglot_* tests
- replace test_rate_limiter_blocks_sixth_call and add the new tests:

def test_rate_limiter_blocks_31st_call(rate_limited_client):
    assert upload(rate_limited_client).status_code == 201
    payload = {"table_name": "users", "method": "GET", "auth_mode": "Token", "language": "Flask"}
    for _ in range(30):
        assert rate_limited_client.post("/api/generate-code", json=payload).status_code == 200
    blocked = rate_limited_client.post("/api/generate-code", json=payload)
    assert blocked.status_code == 429
    assert blocked.get_json()["success"] is False


def test_upload_rejects_schema_without_tables(client):
    response = upload(client, content=b"SELECT 1;")
    assert response.status_code == 400
    assert response.get_json()["error"] == "No tables found in schema"


def test_generate_returns_files_and_notes(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={"table_name": "users", "method": "GET", "auth_mode": "Token", "language": "Flask"},
    )
    body = response.get_json()
    assert response.status_code == 200
    assert body["files"][0]["name"] == "users_routes.py"
    assert body["notes"]


def test_generate_rejects_unsupported_mode_and_framework(client):
    assert upload(client).status_code == 201
    base = {"table_name": "users", "method": "GET", "auth_mode": "Token"}
    assert client.post("/api/generate-code", json={**base, "language": "Gin"}).status_code == 400
    response = client.post(
        "/api/generate-code",
        json={**base, "language": "Express.js", "output_mode": "tests"},
    )
    assert response.status_code == 400

.env
- remove GEMINI_API_KEY and GEMINI_MODEL
