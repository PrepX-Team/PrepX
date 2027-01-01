
document.addEventListener('DOMContentLoaded', function () {

    // ==========================================
    // SUBJECT AND TOPIC DROPDOWN MANAGEMENT
    // ==========================================

    const subjectField = document.getElementById('id_subject');
    const topicField = document.getElementById('id_topic');

    if (!subjectField || !topicField) {
        return;
    }

    /**
     * Load topics belonging to the selected subject.
     *
     * @param {string|number} subjectId
     * @param {string|number} selectedTopic
     */
    async function loadTopics(subjectId, selectedTopic = '') {

        // Reset topic dropdown
        topicField.innerHTML = '';

        if (!subjectId) {
            const option = document.createElement('option');
            option.value = '';
            option.textContent = 'Select a subject first';

            topicField.appendChild(option);
            topicField.disabled = true;
            return;
        }

        // Show loading state
        topicField.disabled = true;

        const loadingOption = document.createElement('option');
        loadingOption.value = '';
        loadingOption.textContent = 'Loading topics...';

        topicField.appendChild(loadingOption);

        try {

            // Fetch topics from Django API
            const response = await fetch(
                `/subjects/api/topics/?subject_id=${encodeURIComponent(subjectId)}`
            );

            if (!response.ok) {
                throw new Error(
                    `Failed to load topics. HTTP Status: ${response.status}`
                );
            }

            const data = await response.json();

            // Clear previous options
            topicField.innerHTML = '';

            // Default option
            const defaultOption = document.createElement('option');
            defaultOption.value = '';
            defaultOption.textContent = 'Select topic';

            topicField.appendChild(defaultOption);

            // Populate topics
            data.forEach(function (topic) {

                const option = document.createElement('option');

                option.value = topic.id;
                option.textContent = topic.name;

                // Preserve previously selected topic
                if (
                    String(topic.id) === String(selectedTopic)
                ) {
                    option.selected = true;
                }

                topicField.appendChild(option);

            });

            // Enable dropdown
            topicField.disabled = false;

            if (data.length === 0) {
                defaultOption.textContent = 'No topics available';
            }

        } catch (error) {

            console.error('Error loading topics:', error);

            topicField.innerHTML = '';

            const errorOption = document.createElement('option');
            errorOption.value = '';
            errorOption.textContent = 'Error loading topics';

            topicField.appendChild(errorOption);

            topicField.disabled = true;
        }
    }

    // ==========================================
    // SUBJECT CHANGE EVENT
    // ==========================================

    subjectField.addEventListener('change', function () {

        const subjectId = this.value;

        // Clear previously selected topic
        loadTopics(subjectId);

    });

    // ==========================================
    // INITIAL PAGE LOAD
    // ==========================================

    // Load topics automatically when the page opens.
    // Preserve an existing topic selection if available.

    loadTopics(
        subjectField.value,
        topicField.dataset.selectedTopic || topicField.value
    );

});
