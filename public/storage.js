/** 使用浏览器 IndexedDB 保存用户自行整理的 TXT 或 Markdown 片段。 */

(() => {
  const DATABASE_NAME = "railway-classroom-local-documents";
  const DATABASE_VERSION = 1;
  const STORE_NAME = "documents";

  function openDatabase() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
      request.onupgradeneeded = () => {
        const database = request.result;
        if (!database.objectStoreNames.contains(STORE_NAME)) {
          database.createObjectStore(STORE_NAME, { keyPath: "document_id" });
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error("无法打开本地资料库"));
    });
  }

  async function listDocuments() {
    const database = await openDatabase();
    try {
      return await new Promise((resolve, reject) => {
        const request = database.transaction(STORE_NAME, "readonly").objectStore(STORE_NAME).getAll();
        request.onsuccess = () => {
          const documents = Array.isArray(request.result) ? request.result : [];
          documents.sort((left, right) => (right.created_at || 0) - (left.created_at || 0));
          resolve(documents);
        };
        request.onerror = () => reject(request.error || new Error("无法读取本地资料"));
      });
    } finally {
      database.close();
    }
  }

  async function saveDocument(documentRecord) {
    const database = await openDatabase();
    try {
      await new Promise((resolve, reject) => {
        const transaction = database.transaction(STORE_NAME, "readwrite");
        transaction.objectStore(STORE_NAME).put(documentRecord);
        transaction.oncomplete = () => resolve();
        transaction.onerror = () => reject(transaction.error || new Error("无法保存本地资料"));
      });
    } finally {
      database.close();
    }
  }

  async function deleteDocument(documentId) {
    const database = await openDatabase();
    try {
      await new Promise((resolve, reject) => {
        const transaction = database.transaction(STORE_NAME, "readwrite");
        transaction.objectStore(STORE_NAME).delete(documentId);
        transaction.oncomplete = () => resolve();
        transaction.onerror = () => reject(transaction.error || new Error("无法删除本地资料"));
      });
    } finally {
      database.close();
    }
  }

  async function getQueryPassages() {
    const documents = await listDocuments();
    return documents.flatMap((documentRecord) =>
      documentRecord.passages.map((passage) => ({
        id: passage.id,
        document_id: documentRecord.document_id,
        document_title: documentRecord.title,
        title: passage.title,
        text: passage.text,
        source_label: documentRecord.source_label || "",
      })),
    );
  }

  window.RailwayStorage = {
    listDocuments,
    saveDocument,
    deleteDocument,
    getQueryPassages,
  };
})();
